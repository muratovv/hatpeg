---
schema_version: 1
type: prompt
block: RULES
heading: deploy
---

---
schema: 1
consent:
  - name: make.deploy
    binary: make
    args: [deploy]
---

`make deploy` закрыт. Грант: отдельной командой `consent make.deploy 20`, дождись ок, затем один `make deploy`. Дальше остановись. Рядом с глаголом других команд нет.
