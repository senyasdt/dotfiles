# Terminal Themes · DEV-243

В PowerShell из корня рабочей копии dotfiles выполните одну из команд. Установщику нужны Python 3.11+, Git, chezmoi и установленный Windows Terminal. Он проверяет исходные файлы относительно версии bf3140e и отказывается заменять неизвестные правки.

```powershell
python provision/windows/install_terminal_theme.py --check
python provision/windows/install_terminal_theme.py
python provision/windows/install_terminal_theme.py --undo
```

Флаг `--check` проверяет текущие Windows-файлы без установки. Флаг `--windows-only` ограничивает установку или откат Windows. Полная установка сначала применяет Windows, затем проверяет Ubuntu. Если WSL недоступна, Windows остаётся настроенной. После исправления причины можно повторить установку. Резервные копии расположены в `~/.cache/terminal-themes-v1` на соответствующей стороне. При последующих изменениях файлов откат остановится. Перед откатом вернитесь к исходной теме.

## Использование

В палитре команд WezTerm выберите Theme и нужную тему. Эталонные цвета берутся из выбранного TOML в themes. Активный выбор хранится в active_scheme.toml. Windows Terminal показывает имя схемы Dotfiles Sync. В ней находятся цвета выбранной темы. При смене темы заново откройте оболочки, чтобы перечитать PSReadLine, Zsh, fzf и приглашение. Если профиль был восстановлен через chezmoi или Manage-Appearance, используйте Theme | Sync terminals для повторного экспорта в Windows Terminal. Этот же пункт переносит текущую прозрачность в профили PowerShell и WSL.

- Theme | Generate from wallpaper использует Matugen, jq и python3 в Ubuntu. Нужен доступ к powershell.exe из WSL. При ошибке до записи остаётся предыдущая палитра.
- Theme | Restore previous возвращает последний вариант, включая повторную генерацию.
- В Zsh при отсутствии oh-my-posh сохраняется Spaceship. Установщик не скачивает приложения. Поддерживается исходный .zshrc из dotfiles. Шаблон и установленный файл проверяются до записи.
- Адаптер для Neovim дополняет текущий theme_sync.lua, сохраняя установленный WezTone. Отдельные цвета LazyGit и оформление заголовка Windows в эту версию не входят.

## Проверка

```powershell
python -B -X utf8 provision/tests/test_terminal_theme.py
```

Вручную проверьте команду с аргументом и строкой, Git, Tab, Ctrl+R и подсказку истории в PowerShell и Zsh в обоих терминалах. Сравните Nord Cold Grey, Forest и тему из обоев после перезапуска. Вернитесь к исходному выбору. Перед объединением ветки ещё требуется проверить действия на реальном HOMEPC.
