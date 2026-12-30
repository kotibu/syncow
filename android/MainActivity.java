package app.syncow.lan;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.graphics.Color;
import android.graphics.SurfaceTexture;
import android.hardware.Camera;
import android.net.Uri;
import android.os.*;
import android.provider.OpenableColumns;
import android.view.*;
import android.widget.*;
import com.google.zxing.*;
import com.google.zxing.common.HybridBinarizer;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;

@SuppressWarnings("deprecation")
public final class MainActivity extends Activity {
    private static final int BACKGROUND = Color.rgb(17, 21, 33);
    private static final int INK = Color.rgb(235, 241, 252);
    private static final int MINT = Color.rgb(127, 224, 191);
    private final Handler ui = new Handler(Looper.getMainLooper());
    private LinearLayout content;
    private TextView status;
    private EditText pairing;
    private Camera camera;
    private boolean scanning;
    private boolean sending;
    private boolean sharing;
    private final Runnable refresh = new Runnable() {
        @Override public void run() {
            if (status != null && !sending && !sharing) status.setText(Receiver.status);
            ui.postDelayed(this, 500);
        }
    };

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setStatusBarColor(BACKGROUND);
        getWindow().setNavigationBarColor(BACKGROUND);
        getWindow().getDecorView().setSystemUiVisibility(0);
        home();
        ui.post(refresh);
        String action = getIntent().getAction();
        sharing = Intent.ACTION_SEND.equals(action) || Intent.ACTION_SEND_MULTIPLE.equals(action);
        if (sharing) {
            if (Link.saved(this).isEmpty()) status.setText("Сначала подключите ПК по QR");
            else sendShared();
        }
    }

    private int dp(int value) { return Math.round(getResources().getDisplayMetrics().density * value); }

    private void screen() {
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(BACKGROUND);
        LinearLayout outer = new LinearLayout(this);
        outer.setOrientation(LinearLayout.VERTICAL);
        ViewCompatInsets.apply(outer, dp(24));
        scroll.addView(outer);
        content = outer;
        setContentView(scroll);
    }

    private TextView line(String text, int size, int color) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(size);
        view.setTextColor(color);
        view.setPadding(0, dp(5), 0, dp(13));
        content.addView(view);
        return view;
    }

    private void button(String text, Runnable action) {
        Button view = new Button(this);
        view.setText(text);
        view.setAllCaps(false);
        view.setTextColor(BACKGROUND);
        view.setBackgroundTintList(android.content.res.ColorStateList.valueOf(MINT));
        view.setOnClickListener(v -> action.run());
        content.addView(view, new LinearLayout.LayoutParams(-1, dp(55)));
    }

    private void home() {
        scanning = false;
        closeCamera();
        screen();
        line("Syncow", 40, INK);
        status = line(Receiver.status, 16, MINT);
        line("Откройте Syncow на ПК в той же сети. После подключения текст с ПК можно сразу вставить в любом приложении.", 16, INK);
        button("Сканировать QR с ПК", this::askCamera);
        pairing = new EditText(this);
        pairing.setHint("Или вставьте строку подключения");
        pairing.setHintTextColor(0xff9aaac3);
        pairing.setTextColor(INK);
        pairing.setSingleLine(true);
        pairing.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        content.addView(pairing);
        button("Подключить по строке", () -> pair(pairing.getText().toString()));
        if (!Link.saved(this).isEmpty()) {
            button("Включить приём", this::startReception);
            button("Остановить приём", () -> stopService(new Intent(this, Receiver.class)));
            button("Отправить текст из буфера на ПК", this::sendClipboard);
            button("Отправить файл на ПК", this::chooseFiles);
        }
        line("Полученные файлы · Download/Syncow", 14, 0xff9aaac3);
    }

    private void pair(String code) {
        try {
            new Link(code);
            getSharedPreferences("syncow", MODE_PRIVATE).edit().putString("connection", code.trim()).apply();
            home();
            startReception();
            if (sharing) sendShared();
        } catch (Exception e) {
            Toast.makeText(this, "Нужен QR-код или строка подключения Syncow", Toast.LENGTH_LONG).show();
        }
    }

    private void startReception() {
        startForegroundService(new Intent(this, Receiver.class).putExtra("reconnect", true));
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 2);
        }
    }

    private void askCamera() {
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) scan();
        else requestPermissions(new String[]{Manifest.permission.CAMERA}, 1);
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code == 1 && results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) scan();
    }

    private void scan() {
        scanning = true;
        screen();
        status = null;
        line("Наведите камеру на QR-код ПК", 21, INK);
        TextureView preview = new TextureView(this);
        content.addView(preview, new LinearLayout.LayoutParams(-1, dp(360)));
        button("Назад", this::home);
        preview.setSurfaceTextureListener(new TextureView.SurfaceTextureListener() {
            @Override public void onSurfaceTextureAvailable(SurfaceTexture surface, int width, int height) {
                try {
                    camera = Camera.open();
                    Camera.Parameters params = camera.getParameters();
                    if (params.getSupportedFocusModes().contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE)) {
                        params.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
                        camera.setParameters(params);
                    }
                    Camera.CameraInfo info = new Camera.CameraInfo();
                    Camera.getCameraInfo(0, info);
                    int angle = getWindowManager().getDefaultDisplay().getRotation() * 90;
                    camera.setDisplayOrientation((info.orientation - angle + 360) % 360);
                    camera.setPreviewTexture(surface);
                    camera.startPreview();
                    nextFrame();
                } catch (Exception e) {
                    home();
                    Toast.makeText(MainActivity.this, "Камера недоступна. Вставьте строку подключения.", Toast.LENGTH_LONG).show();
                }
            }
            @Override public void onSurfaceTextureSizeChanged(SurfaceTexture surface, int width, int height) {}
            @Override public boolean onSurfaceTextureDestroyed(SurfaceTexture surface) { closeCamera(); return true; }
            @Override public void onSurfaceTextureUpdated(SurfaceTexture surface) {}
        });
    }

    private void nextFrame() {
        if (camera == null || !scanning) return;
        camera.setOneShotPreviewCallback((data, source) -> {
            Camera.Size size = source.getParameters().getPreviewSize();
            try {
                PlanarYUVLuminanceSource image = new PlanarYUVLuminanceSource(
                    data, size.width, size.height, 0, 0, size.width, size.height, false);
                String code = new com.google.zxing.qrcode.QRCodeReader().decode(
                    new BinaryBitmap(new HybridBinarizer(image))).getText();
                new Link(code);
                pair(code);
            } catch (Exception e) {
                ui.postDelayed(this::nextFrame, 145);
            }
        });
    }

    private void closeCamera() {
        if (camera == null) return;
        camera.setOneShotPreviewCallback(null);
        camera.release();
        camera = null;
    }

    private void chooseFiles() {
        Intent picker = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        picker.setType("*/*");
        picker.addCategory(Intent.CATEGORY_OPENABLE);
        picker.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        startActivityForResult(picker, 3);
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != 3 || result != RESULT_OK || data == null) return;
        ArrayList<Uri> uris = new ArrayList<>();
        if (data.getClipData() != null) {
            for (int i = 0; i < data.getClipData().getItemCount(); i++) uris.add(data.getClipData().getItemAt(i).getUri());
        } else if (data.getData() != null) uris.add(data.getData());
        send(null, uris);
    }

    private void sendClipboard() {
        ClipData clip = getSystemService(ClipboardManager.class).getPrimaryClip();
        CharSequence value = clip == null || clip.getItemCount() == 0 ? null : clip.getItemAt(0).getText();
        if (value == null) Toast.makeText(this, "В буфере нет текста", Toast.LENGTH_SHORT).show();
        else send(value.toString(), new ArrayList<>());
    }

    private void sendShared() {
        Intent intent = getIntent();
        ArrayList<Uri> uris = new ArrayList<>();
        if (Intent.ACTION_SEND_MULTIPLE.equals(intent.getAction())) {
            ArrayList<Uri> values = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
            if (values != null) uris.addAll(values);
        } else {
            Uri uri = intent.getParcelableExtra(Intent.EXTRA_STREAM);
            if (uri != null) uris.add(uri);
        }
        CharSequence text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
        send(text == null ? null : text.toString(), uris);
    }

    private void send(String value, ArrayList<Uri> uris) {
        if (sending) return;
        sending = true;
        status.setText("Отправка на ПК…");
        new Thread(() -> {
            try {
                Link link = new Link(Link.saved(this));
                if (!uris.isEmpty()) {
                    for (Uri uri : uris) uploadFile(link, uri);
                } else if (value != null) {
                    byte[] data = value.getBytes(StandardCharsets.UTF_8);
                    if (data.length > Link.MAX_TEXT) throw new IOException("Текст больше 256 КБ");
                    link.upload("/text", null, new ByteArrayInputStream(data), data.length);
                } else throw new IOException("Нет данных для отправки");
                ui.post(() -> {
                    sending = false;
                    Toast.makeText(this, "Отправлено на ПК", Toast.LENGTH_SHORT).show();
                    if (sharing) finish();
                });
            } catch (Exception e) {
                ui.post(() -> {
                    sending = false;
                    String message = "Ошибка отправки · " + (e.getMessage() == null ? "проверьте соединение" : e.getMessage());
                    if (status != null) status.setText(message);
                    Toast.makeText(this, message, Toast.LENGTH_LONG).show();
                });
            }
        }, "Syncow-upload").start();
    }

    private void uploadFile(Link link, Uri uri) throws Exception {
        if (uri == null || !"content".equals(uri.getScheme())) throw new IOException("Файл недоступен");
        String name = "file";
        long size = -1;
        try (Cursor metadata = getContentResolver().query(uri,
                new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE}, null, null, null)) {
            if (metadata != null && metadata.moveToFirst()) {
                if (!metadata.isNull(0)) name = metadata.getString(0);
                if (!metadata.isNull(1)) size = metadata.getLong(1);
            }
        }
        if (size > Link.MAX_FILE) throw new IOException("Файл больше 100 МБ");
        try (InputStream input = getContentResolver().openInputStream(uri)) {
            if (input == null) throw new IOException("Файл недоступен");
            if (size >= 0) {
                link.upload("/file", name, input, size);
                return;
            }
            File staging = File.createTempFile("upload-", ".part", getCacheDir());
            try {
                try (OutputStream disk = new FileOutputStream(staging)) {
                    byte[] buffer = new byte[65536];
                    int count;
                    long total = 0;
                    while ((count = input.read(buffer)) != -1) {
                        total += count;
                        if (total > Link.MAX_FILE) throw new IOException("Файл больше 100 МБ");
                        disk.write(buffer, 0, count);
                    }
                }
                try (InputStream disk = new FileInputStream(staging)) {
                    link.upload("/file", name, disk, staging.length());
                }
            } finally { staging.delete(); }
        }
    }

    @Override protected void onPause() {
        if (scanning) home();
        super.onPause();
    }

    @Override protected void onDestroy() {
        ui.removeCallbacksAndMessages(null);
        closeCamera();
        super.onDestroy();
    }

    private static final class ViewCompatInsets {
        static void apply(View view, int margin) {
            view.setPadding(margin, margin, margin, margin);
            view.setOnApplyWindowInsetsListener((target, insets) -> {
                if (Build.VERSION.SDK_INT >= 30) {
                    android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars());
                    target.setPadding(margin + bars.left, margin + bars.top,
                            margin + bars.right, margin + bars.bottom);
                }
                return insets;
            });
        }
    }
}
