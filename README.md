<div align="center">
  <img src="assets/cover.svg" width="100%" alt="Syncow — с ПК на телефон и обратно">
  <br><br>
  <img src="assets/stack.svg" width="360" alt="Linux, Windows, Android 10+, локальная сеть, файлы до 100 МБ">
  <p><strong>Syncow</strong> передаёт текст и файлы между компьютером и Android по локальной сети.<br>Выделите ссылку на ПК, нажмите <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>C</kbd> и вставьте её на телефоне.</p>
  <h3><a href="https://github.com/kotibu/syncow/raw/d68a06fbc5595521179870981481637ab98c6f79/syncow-linux-x86_64.tar.gz">↓ Скачать для Linux x86-64</a></h3>
  <p><a href="https://github.com/kotibu/syncow/releases/tag/linux-v0.1.0">Релиз и SHA-256</a> · <a href="#подключение">Подключение</a> · <a href="#сборка">Сборка для всех платформ</a></p>
</div>

> [!NOTE]
> Готовая сборка есть для **Linux x86-64**. Клиенты [Windows](windows/) и [Android](android/) собираются из исходников. На телефоне нужен Android 10 или новее.

## Подключение

1. Подключите компьютер и телефон к одной сети Wi-Fi. Запустите Syncow на обоих устройствах.
2. На компьютере выберите IPv4-адрес из сети телефона. На Android нажмите **Сканировать QR с ПК** и наведите камеру на код.
3. Нажмите **Включить приём** на телефоне. Когда на ПК появится **Телефон на связи**, можно отправлять файлы и текст.

Если камера недоступна, на ПК нажмите **Скопировать подключение**, а на Android выберите **Подключить по строке**. Если соединения нет, проверьте, разрешён ли для Syncow входящий TCP-порт `47832` в локальной сети.

> [!WARNING]
> QR-код и строка подключения дают доступ к обмену с вашим ПК. Не публикуйте их и не включайте в скриншоты.

## Как отправить

| Что передать | Действие |
| --- | --- |
| Выделенный текст с ПК | <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>C</kbd> |
| Содержимое буфера ПК | <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>V</kbd> |
| Файл с ПК | **Отправить файл** → выберите один или несколько файлов |
| Текст или файл с Android | Откройте системное меню **Поделиться** → **Syncow** |

Текст попадает в системный буфер обмена. На ПК файлы сохраняются в `~/Downloads/Syncow`. За одну передачу можно отправить до **256 КБ текста** или **100 МБ на файл**.

## Запуск в Linux

Распакуйте архив и запустите приложение в графической сессии. Устанавливать Python для готовой сборки не нужно.

```sh
tar -xzf syncow-linux-x86_64.tar.gz
./syncow
```

| Сессия | Управление |
| --- | --- |
| **X11** | Горячие клавиши работают глобально. Ctrl+Alt+C читает выделение PRIMARY. Ctrl+Alt+V отправляет текст или локальные файлы в формате `text/uri-list`. |
| **Wayland** | Нужен XWayland. Используйте кнопки **Отправить буфер** и **Отправить файл**. Глобальные клавиши отключены. |

Для фоновой работы сверните окно. Закрытие окна завершает клиент. Для кнопки **Полученные файлы** нужен `xdg-open`.

Сборка проверена на Debian 13 x86-64 с X11. Обмен тестировался локально. Работа с физическим телефоном и в Wayland пока не проверена. На старых системах с несовместимой glibc запустите клиент из исходников.

<details>
<summary><strong>Где хранятся настройки подключения</strong></summary>

По умолчанию Linux-клиент сохраняет данные сопряжения в `~/.config/syncow`. Если задана переменная `XDG_CONFIG_HOME`, используется `$XDG_CONFIG_HOME/syncow`. При переходе с Windows отсканируйте новый QR-код.

</details>

## Сборка

<details>
<summary><strong>Linux · Python и Tkinter</strong></summary>

На Debian установите `python3-venv`, `python3-tk` и `binutils`. Из корня репозитория выполните

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r linux/requirements.txt
python -m unittest discover -s tests -v
python linux/desktop.py
```

Чтобы собрать архив в `dist/`, запустите `./linux/build.sh` на Linux x86-64 в том же окружении.

</details>

<details>
<summary><strong>Windows · Python 3.11</strong></summary>

Из корня репозитория выполните в PowerShell

```powershell
cd windows
python -m pip install -r requirements.txt
python -m PyInstaller --onefile --windowed --paths .. --name Syncow desktop.py
```

Готовый файл появится в `windows/dist/Syncow.exe`.

</details>

<details>
<summary><strong>Android · JDK 17 и Android SDK 35</strong></summary>

1. Укажите путь к JDK 17 в `JAVA_HOME`, а к Android SDK в `ANDROID_HOME`.
2. Установите SDK Platform 35 и Build-Tools 35.0.1.
3. Сохраните ZXing Core 3.5.3 как `android/zxing.jar`.
4. В PowerShell запустите из корня репозитория `./android/build-android.ps1`.

При первой сборке создаётся локальный ключ подписи. Сохраните его для обновлений. Если ключ изменился, перед установкой придётся удалить APK с предыдущей подписью.

</details>
