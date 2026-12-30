package app.syncow.lan;

import android.content.Context;
import java.io.*;
import java.net.*;
import java.security.*;
import java.security.cert.*;
import javax.net.ssl.*;

final class Link {
    static final int MAX_TEXT = 256 * 1024;
    static final int MAX_FILE = 100 * 1024 * 1024;

    private final String base;
    private final String token;
    private final SSLSocketFactory factory;

    Link(String code) throws Exception {
        String[] parts = code.trim().split("\\|", -1);
        if (parts.length != 5 || !parts[0].equals("syncow1")
                || !parts[1].matches("[0-9]{1,3}(\\.[0-9]{1,3}){3}")
                || !parts[2].equals("47832") || !parts[3].matches("[a-f0-9]{64}")
                || !parts[4].matches("[A-Za-z0-9_-]{32}")) {
            throw new IllegalArgumentException("Некорректная строка подключения");
        }
        for (String octet : parts[1].split("\\.")) {
            if (Integer.parseInt(octet) > 255) throw new IllegalArgumentException("Некорректный адрес ПК");
        }
        base = "https://" + parts[1] + ":" + parts[2];
        token = parts[4];
        byte[] pin = new byte[32];
        for (int i = 0; i < pin.length; i++) pin[i] = (byte) Integer.parseInt(parts[3].substring(i * 2, i * 2 + 2), 16);
        SSLContext tls = SSLContext.getInstance("TLS");
        tls.init(null, new TrustManager[] {new X509TrustManager() {
            @Override public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
            @Override public void checkClientTrusted(X509Certificate[] chain, String auth) throws CertificateException {
                throw new CertificateException("Client certificates are unsupported");
            }
            @Override public void checkServerTrusted(X509Certificate[] chain, String auth) throws CertificateException {
                if (chain == null || chain.length == 0) throw new CertificateException("Syncow certificate missing");
                chain[0].checkValidity();
                try {
                    byte[] digest = MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded());
                    if (!MessageDigest.isEqual(pin, digest)) throw new CertificateException("Syncow certificate mismatch");
                } catch (NoSuchAlgorithmException e) {
                    throw new CertificateException(e);
                }
            }
        }}, null);
        factory = tls.getSocketFactory();
    }

    static String saved(Context context) {
        return context.getSharedPreferences("syncow", Context.MODE_PRIVATE).getString("connection", "");
    }

    HttpsURLConnection connect(String path) throws IOException {
        HttpsURLConnection conn = (HttpsURLConnection) new URL(base + path).openConnection(Proxy.NO_PROXY);
        conn.setSSLSocketFactory(factory);
        // The pairing QR authenticates the exact certificate inside the TLS handshake.
        conn.setHostnameVerifier((host, session) -> true);
        conn.setInstanceFollowRedirects(false);
        conn.setConnectTimeout(4000);
        conn.setReadTimeout(20000);
        conn.setRequestProperty("Authorization", "Bearer " + token);
        return conn;
    }

    static void transfer(InputStream input, OutputStream output, long size) throws IOException {
        byte[] buffer = new byte[65536];
        while (size > 0) {
            int read = input.read(buffer, 0, (int) Math.min(buffer.length, size));
            if (read < 0) throw new EOFException("Передача прервана");
            output.write(buffer, 0, read);
            size -= read;
        }
    }

    void upload(String path, String name, InputStream input, long size) throws IOException {
        HttpsURLConnection conn = connect(path);
        try {
            conn.setRequestMethod("POST");
            conn.setDoOutput(true);
            conn.setFixedLengthStreamingMode(size);
            if (name != null) conn.setRequestProperty("X-Name", URLEncoder.encode(name, "UTF-8"));
            try (OutputStream output = conn.getOutputStream()) {
                transfer(input, output, size);
            }
            if (conn.getResponseCode() != 204) throw new IOException("ПК отклонил передачу");
        } finally {
            conn.disconnect();
        }
    }
}
