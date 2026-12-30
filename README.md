# Syncow

Передача текста и файлов между Windows и Android по локальной сети. Выделите текст на ПК и нажмите Ctrl+Alt+C, чтобы отправить его прямо в системный буфер Android. Ctrl+Alt+V отправляет текущий буфер Windows. Для обратной отправки используйте «Поделиться → Syncow».

Откройте обе программы в одной Wi-Fi сети, отсканируйте QR-код Windows-клиента и оставьте фоновый приём включённым. Разрешите входящий TCP 47832 для Syncow в локальной сети. Android 10 и новее. Размер файла до 100 МБ.

## Сборка

Windows требует Python 3.11. Из папки windows:

    python -m pip install -r requirements.txt
    python -m PyInstaller --onefile --windowed --name Syncow desktop.py

Android требует JDK 17 в JAVA_HOME, Android SDK Platform 35 и Build-Tools 35.0.1 в ANDROID_HOME и файл ZXing Core 3.5.3 под именем zxing.jar в папке android. Запустите android/build-android.ps1 в PowerShell. Локальный ключ создаётся при первой сборке. Сборка с новым ключом устанавливается отдельно от APK, подписанного предыдущим ключом, после удаления предыдущего APK.
