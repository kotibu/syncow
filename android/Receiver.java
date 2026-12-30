package app.syncow.lan;

import android.app.*;
import android.content.*;
import android.os.*;
import android.provider.MediaStore;
import android.webkit.MimeTypeMap;
import java.io.*;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import javax.net.ssl.HttpsURLConnection;

public final class Receiver extends Service {
    static volatile String status = "Приём выключен";
    private Thread worker;
    private volatile HttpsURLConnection request;
    private volatile boolean stopped;
    private NotificationManager notifications;

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public void onCreate() {
        notifications = getSystemService(NotificationManager.class);
        notifications.createNotificationChannel(new NotificationChannel("sync", "Приём Syncow", NotificationManager.IMPORTANCE_LOW));
        notifications.createNotificationChannel(new NotificationChannel("files", "Полученные файлы", NotificationManager.IMPORTANCE_DEFAULT));
    }

    @Override public int onStartCommand(Intent intent, int flags, int id) {
        if (worker == null) {
            update("Подключаемся к ПК…");
            startForeground(1, notification("sync", status, null));
            worker = new Thread(this::receive, "Syncow-receiver");
            worker.start();
        } else if (intent != null && intent.getBooleanExtra("reconnect", false)) {
            HttpsURLConnection current = request;
            if (current != null) new Thread(current::disconnect).start();
        }
        return START_STICKY;
    }

    private Notification notification(String channel, String message, UriTarget target) {
        Intent open = target == null ? new Intent(this, MainActivity.class) :
            new Intent(Intent.ACTION_VIEW).setDataAndType(target.uri, target.mime)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        int requestId = target == null ? 0 : target.uri.hashCode();
        PendingIntent action = PendingIntent.getActivity(this, requestId, open,
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        return new Notification.Builder(this, channel).setSmallIcon(R.drawable.syncow)
                .setContentTitle("Syncow").setContentText(message).setContentIntent(action)
                .setOngoing(target == null).setAutoCancel(target != null)
                .setOnlyAlertOnce(true).build();
    }

    private void update(String next) {
        if (!status.equals(next) && !stopped) {
            status = next;
            notifications.notify(1, notification("sync", next, null));
        }
    }

    private void receive() {
        String active = "", ack = "";
        boolean hello = true;
        Link link = null;
        while (!stopped) {
            String saved = Link.saved(this);
            HttpsURLConnection conn = null;
            try {
                if (!saved.equals(active) || link == null) {
                    link = new Link(saved);
                    active = saved;
                    ack = "";
                    hello = true;
                }
                conn = link.connect("/next?ack=" + ack + (hello ? "&hello=1" : ""));
                request = conn;
                int response = conn.getResponseCode();
                hello = false;
                if (response == 204) {
                    update("ПК на связи");
                    continue;
                }
                if (response != 200) throw new IOException("Ответ ПК: " + response);
                if (stopped || !active.equals(Link.saved(this))) continue;
                String id = conn.getHeaderField("X-Id");
                if (id == null || !id.matches("[0-9a-f]{24}")) throw new IOException("Некорректный ответ ПК");
                String kind = conn.getHeaderField("X-Kind");
                long size = conn.getContentLengthLong();
                try (InputStream input = conn.getInputStream()) {
                    if ("text".equals(kind) && size >= 0 && size <= Link.MAX_TEXT) {
                        ByteArrayOutputStream text = new ByteArrayOutputStream((int) size);
                        Link.transfer(input, text, size);
                        getSystemService(ClipboardManager.class).setPrimaryClip(
                                ClipData.newPlainText("Syncow", new String(text.toByteArray(), StandardCharsets.UTF_8)));
                        update("Текст получен");
                    } else if ("file".equals(kind) && size >= 0 && size <= Link.MAX_FILE) {
                        String name = URLDecoder.decode(conn.getHeaderField("X-Name"), "UTF-8");
                        saveFile(input, size, name);
                        update("Файл получен · " + name);
                    } else {
                        throw new IOException("Некорректный размер или тип");
                    }
                }
                ack = id;
            } catch (Exception e) {
                hello = true;
                update("Нет связи или передача прервана. Повторяем…");
                try { Thread.sleep(1000); } catch (InterruptedException interrupted) { return; }
            } finally {
                request = null;
                if (conn != null) conn.disconnect();
            }
        }
    }

    private void saveFile(InputStream input, long size, String name) throws Exception {
        name = name.replace('/', '_').replace('\\', '_');
        if (name.isEmpty() || name.equals(".") || name.equals("..")) name = "file";
        int dot = name.lastIndexOf('.');
        String mime = dot < 0 ? null : MimeTypeMap.getSingleton().getMimeTypeFromExtension(
                name.substring(dot + 1).toLowerCase(Locale.ROOT));
        if (mime == null) mime = "application/octet-stream";
        ContentValues info = new ContentValues();
        info.put(MediaStore.Downloads.DISPLAY_NAME, name);
        info.put(MediaStore.Downloads.MIME_TYPE, mime);
        info.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/Syncow");
        info.put(MediaStore.Downloads.IS_PENDING, 1);
        android.net.Uri uri = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, info);
        if (uri == null) throw new IOException("Не удалось создать файл");
        try {
            try (OutputStream output = getContentResolver().openOutputStream(uri)) {
                if (output == null) throw new IOException("Не удалось открыть файл");
                Link.transfer(input, output, size);
            }
            info.clear();
            info.put(MediaStore.Downloads.IS_PENDING, 0);
            getContentResolver().update(uri, info, null, null);
        } catch (Exception error) {
            getContentResolver().delete(uri, null, null);
            throw error;
        }
        notifications.notify(uri.hashCode(), notification("files", "Получен файл · " + name, new UriTarget(uri, mime)));
    }

    @Override public void onDestroy() {
        stopped = true;
        status = "Приём выключен";
        if (worker != null) worker.interrupt();
        HttpsURLConnection current = request;
        if (current != null) new Thread(current::disconnect).start();
        super.onDestroy();
    }

    private static final class UriTarget {
        final android.net.Uri uri;
        final String mime;
        UriTarget(android.net.Uri uri, String mime) { this.uri = uri; this.mime = mime; }
    }
}
