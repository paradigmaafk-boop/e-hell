# Шрифты

В этой папке лежат локальные сабсеты шрифтов, скачанные с Google Fonts.

- **Inter** — SIL Open Font License 1.1, https://github.com/rsms/inter
- **Forum** — SIL Open Font License 1.1, https://github.com/typemachine/forum

Оставлены только сабсеты `cyrillic` и `latin`, потому что сайт русскоязычный,
а англоязычная версия использует латиницу.

При обновлении шрифтов:
1. перегенерировать `fonts.css` и `.woff2`;
2. увеличить `?v=` для `fonts.css` в `templates/_head_assets.html`.
