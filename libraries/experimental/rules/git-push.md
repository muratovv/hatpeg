---
schema_version: 1
type: prompt
block: RULES
heading: git-push
---

---
schema: 1
consent:
  - name: git.push
    binary: git
    args: [push]
---

`git push` закрыт. Грант: отдельной командой `consent git.push 20`, дождись ок, затем один `git push`. Дальше остановись. Рядом с глаголом других команд нет.
