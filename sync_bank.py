# -*- coding: utf-8 -*-
"""把 data.db 的公用题库同步为 content.py 当前定义的题目。

用途：升级题库后，让老师/学生看到的题干、选项、顺序与 content.py 一致。
已存在的题目按题干匹配并保留原 id，历史答卷仍能对应；旧版本中不再存在的题目会被停用，不删除。
"""
import json

import store
from content import QUESTIONNAIRES


# 题干微调：旧题干 -> 新题干，同步时保留原题 id，避免历史答卷对不上
RENAMED_TITLES = {
    "我能很方便地使用智慧教室、创新实验室等新型教学空间开展日常教学活动。":
        "我能很方便地使用智慧教室开展日常教学活动。",
}


def sync_role(conn, role, quiz):
    questions = quiz["questions"]
    rows = conn.execute(
        "SELECT * FROM bank_questions WHERE scope='global' AND role=? ORDER BY id",
        (role,),
    ).fetchall()

    by_title = {}
    for row in rows:
        by_title.setdefault((row["title"] or "").strip(), []).append(row)

    wanted = set()
    added = updated = disabled = 0

    for q in questions:
        title = (q["title"] or "").strip()
        wanted.add(title)
        options = json.dumps(q["options"], ensure_ascii=False) if q.get("options") else None
        scored = 1 if (q["type"] == "likert" and q["section"] == "maturity") else 0
        reverse = 1 if q.get("reverse") else 0

        candidates = by_title.get(title, [])
        if not candidates and title in RENAMED_TITLES:
            candidates = by_title.get(RENAMED_TITLES[title], [])
        if candidates:
            row = candidates.pop(0)
            conn.execute(
                "UPDATE bank_questions SET section=?, no=?, type=?, title=?, options_json=?, "
                "required=?, scored=?, dimension=?, active=1, reverse=?, builtin=1 WHERE id=?",
                (
                    q["section"], q["no"], q["type"], q["title"], options,
                    1 if q["required"] else 0, scored, q.get("dimension"), reverse,
                    row["id"],
                ),
            )
            updated += 1
            for dup in candidates:
                conn.execute("UPDATE bank_questions SET active=0 WHERE id=?", (dup["id"],))
                disabled += 1
            candidates.clear()
        else:
            conn.execute(
                "INSERT INTO bank_questions(scope,school,role,section,no,type,title,options_json,"
                "required,scored,dimension,active,reverse,builtin,created_at) "
                "VALUES('global',NULL,?,?,?,?,?,?,?,?,?,1,?,1,?)",
                (
                    role, q["section"], q["no"], q["type"], q["title"], options,
                    1 if q["required"] else 0, scored, q.get("dimension"), reverse,
                    store.now_str(),
                ),
            )
            added += 1

    for title, leftovers in by_title.items():
        if title in wanted:
            continue
        for row in leftovers:
            if row["active"]:
                conn.execute("UPDATE bank_questions SET active=0 WHERE id=?", (row["id"],))
                disabled += 1

    return added, updated, disabled


def main():
    conn = store.connect()
    try:
        for role, quiz in QUESTIONNAIRES.items():
            added, updated, disabled = sync_role(conn, role, quiz)
            active = conn.execute(
                "SELECT COUNT(*) FROM bank_questions WHERE scope='global' AND role=? AND active=1",
                (role,),
            ).fetchone()[0]
            print(f"{role}: 新增 {added}，更新 {updated}，停用 {disabled}，当前启用 {active} 题")
        conn.commit()
        print("题库同步完成。")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
