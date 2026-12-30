# Syncow

Передача текста и файлов между ПК (Linux или Windows) и Android по локальной сети. Выделите текст на ПК и нажмите Ctrl+Alt+C, чтобы отправить его прямо в системный буфер Android. Ctrl+Alt+V отправляет текущий буфер ПК. Для обратной отправки используйте «Поделиться → Syncow».

Откройте обе программы в одной Wi-Fi сети, отсканируйте QR-код на ПК и оставьте фоновый приём включённым. Разрешите входящий TCP 47832 для Syncow в локальной сети. Android 10 и новее. Размер файла до 100 МБ.

## Linux x86-64

[Скачать Linux-версию](https://github.com/kotibu/syncow/releases/tag/linux-v0.1.0)

Распакуйте архив и запустите клиент из графической сессии.

    tar -xzf syncow-linux-x86_64.tar.gz
    ./syncow

Сборка ориентирована на Debian 13 x86-64 с X11 или XWayland. Python для готового файла не требуется. Для открытия папки загрузок нужен xdg-open. На старых дистрибутивах с несовместимой glibc запустите клиент из исходников.

- Выберите в окне IPv4-адрес интерфейса в одной сети с телефоном. QR-код содержит данные сопряжения, не публикуйте его.
- В X11 Ctrl+Alt+C отправляет выделение PRIMARY. Ctrl+Alt+V отправляет скопированный текст или локальные файлы из буфера в формате text/uri-list.
- В Wayland через XWayland используйте кнопки «Отправить буфер» и «Отправить файл». Глобальная регистрация клавиш отключена.
- Полученный текст попадает в буфер, файлы сохраняются в ~/Downloads/Syncow. Для фоновой работы сверните окно. Закрытие окна завершает клиент.
- Данные сопряжения находятся в ~/.config/syncow или в $XDG_CONFIG_HOME/syncow. При переходе с Windows отсканируйте новый код.

### Сборка Linux

Для Debian установите python3-venv, python3-tk и binutils. Из корня репозитория выполните

    python3 -m venv .venv
    . .venv/bin/activate
    python -m pip install -r linux/requirements.txt
    python -m unittest discover -s tests -v
    python linux/desktop.py

Для получения архива в dist/ запустите ./linux/build.sh на Linux x86-64 в том же окружении.

## Сборка Windows и Android

Windows требует Python 3.11. Из папки windows:

    python -m pip install -r requirements.txt
    python -m PyInstaller --onefile --windowed --paths .. --name Syncow desktop.py

Android требует JDK 17 в JAVA_HOME, Android SDK Platform 35 и Build-Tools 35.0.1 в ANDROID_HOME и файл ZXing Core 3.5.3 под именем zxing.jar в папке android. Запустите android/build-android.ps1 в PowerShell. Локальный ключ создаётся при первой сборке. Сборка с новым ключом устанавливается отдельно от APK, подписанного предыдущим ключом, после удаления предыдущего APK.
