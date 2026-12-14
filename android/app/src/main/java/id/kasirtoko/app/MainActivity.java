package id.kasirtoko.app;

import android.Manifest;
import android.annotation.SuppressLint;
import android.content.ContentValues;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.webkit.MimeTypeMap;
import android.webkit.PermissionRequest;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.ComponentActivity;
import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

public class MainActivity extends ComponentActivity {

    private static boolean serverStarted = false;
    private static final String HOST = "127.0.0.1";   // ganti "0.0.0.0" bila HP kasir lain ingin ikut membuka aplikasi ini
    private static final int PORT = 8000;

    private WebView web;
    private TextView status;
    private ValueCallback<Uri[]> fileCallback;
    private PermissionRequest pendingPermission;

    private final ActivityResultLauncher<android.content.Intent> fileChooser =
            registerForActivityResult(new ActivityResultContracts.StartActivityForResult(), r -> {
                if (fileCallback != null) {
                    fileCallback.onReceiveValue(
                            WebChromeClient.FileChooserParams.parseResult(r.getResultCode(), r.getData()));
                    fileCallback = null;
                }
            });

    private final ActivityResultLauncher<String> cameraPermission =
            registerForActivityResult(new ActivityResultContracts.RequestPermission(), granted -> {
                PermissionRequest req = pendingPermission;
                pendingPermission = null;
                if (req != null) {
                    if (granted) req.grant(req.getResources()); else req.deny();
                }
            });

    @SuppressLint({"SetJavaScriptEnabled", "JavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        status = new TextView(this);
        status.setText("Menyiapkan Kasir Toko...");
        status.setTextSize(16f);
        status.setPadding(48, 96, 48, 48);

        web = new WebView(this);
        WebSettings st = web.getSettings();
        st.setJavaScriptEnabled(true);
        st.setDomStorageEnabled(true);
        st.setMediaPlaybackRequiresUserGesture(false);
        st.setCacheMode(WebSettings.LOAD_DEFAULT);
        st.setAllowFileAccess(false);
        web.addJavascriptInterface(new SaveBridge(), "AndroidSave");
        web.setWebViewClient(new WebViewClient());
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> cb, FileChooserParams params) {
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = cb;
                try {
                    fileChooser.launch(params.createIntent());
                    return true;
                } catch (Exception e) {
                    fileCallback = null;
                    return false;
                }
            }

            @Override
            public void onPermissionRequest(final PermissionRequest request) {
                runOnUiThread(() -> {
                    boolean wantsCamera = false;
                    for (String r : request.getResources()) {
                        if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(r)) wantsCamera = true;
                    }
                    if (!wantsCamera) { request.deny(); return; }
                    if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
                        request.grant(request.getResources());
                    } else {
                        pendingPermission = request;
                        cameraPermission.launch(Manifest.permission.CAMERA);
                    }
                });
            }
        });

        // Unduhan (cadangan, Excel, dst): diambil lewat JavaScript lalu disimpan ke folder Download.
        web.setDownloadListener((url, userAgent, contentDisposition, mime, length) -> {
            String m = (mime == null || mime.isEmpty()) ? "application/octet-stream" : mime;
            String name = URLUtil.guessFileName(url, contentDisposition, m);
            final String js =
                    "(async function(){try{" +
                    "const r=await fetch(" + jsString(url) + ");" +
                    "const b=await r.blob();" +
                    "const fr=new FileReader();" +
                    "fr.onloadend=function(){AndroidSave.save(String(fr.result).split(',')[1]||''," + jsString(m) + "," + jsString(name) + ");};" +
                    "fr.readAsDataURL(b);" +
                    "}catch(e){AndroidSave.fail(String(e));}})();";
            runOnUiThread(() -> web.evaluateJavascript(js, null));
        });

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (web.canGoBack()) {
                    web.goBack();
                } else {
                    setEnabled(false);
                    getOnBackPressedDispatcher().onBackPressed();
                }
            }
        });

        setContentView(status);
        startServer();
    }

    private static String jsString(String s) {
        return "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", " ") + "\"";
    }

    private void startServer() {
        try {
            // index.html & seed.json ikut dibawa di assets; salin ulang tiap start supaya selalu versi terbaru.
            for (String n : new String[]{"index.html", "seed.json"}) {
                try (InputStream in = getAssets().open(n);
                     OutputStream out = new FileOutputStream(new File(getFilesDir(), n))) {
                    byte[] buf = new byte[16384];
                    int k;
                    while ((k = in.read(buf)) > 0) out.write(buf, 0, k);
                }
            }
        } catch (Exception e) {
            status.setText("Gagal menyiapkan berkas: " + e.getMessage());
            return;
        }
        if (!Python.isStarted()) Python.start(new AndroidPlatform(this));
        final PyObject py = Python.getInstance().getModule("android_main");
        if (!serverStarted) {
            serverStarted = true;
            Thread t = new Thread(() -> {
                try {
                    py.callAttr("start", getFilesDir().getAbsolutePath(), HOST, PORT);
                } catch (Exception e) {
                    runOnUiThread(() -> status.setText("Server gagal jalan:\n" + e.getMessage()));
                }
            }, "kasir-server");
            t.setDaemon(true);
            t.start();
        }
        new Thread(() -> {
            int port = -1;
            for (int i = 0; i < 120 && port < 0; i++) {   // tunggu maksimal ~30 detik
                PyObject p = py.callAttr("port");
                if (p != null) {
                    int n = p.toInt();
                    try {
                        HttpURLConnection c = (HttpURLConnection) new URL("http://127.0.0.1:" + n + "/").openConnection();
                        c.setConnectTimeout(500);
                        c.setReadTimeout(1500);
                        int code = c.getResponseCode();
                        if (code >= 200 && code < 400) port = n;
                    } catch (Exception ignored) { }
                }
                if (port < 0) {
                    try { Thread.sleep(250); } catch (InterruptedException ignored) { }
                }
            }
            final int fp = port;
            runOnUiThread(() -> {
                if (fp < 0) {
                    status.setText("Server tidak merespons. Tutup aplikasi lalu buka lagi.");
                } else {
                    setContentView(web);
                    web.loadUrl("http://localhost:" + fp + "/");
                }
            });
        }).start();
    }

    /** Dipanggil dari JavaScript di halaman untuk menyimpan berkas ke folder Download. */
    public class SaveBridge {
        @JavascriptInterface
        public void save(String base64, String mime, String name) {
            try {
                byte[] bytes = Base64.decode(base64, Base64.DEFAULT);
                String ext = MimeTypeMap.getSingleton().getExtensionFromMimeType(mime);
                final String fname = (name.contains(".") || ext == null) ? name : name + "." + ext;
                ContentValues values = new ContentValues();
                values.put(MediaStore.Downloads.DISPLAY_NAME, fname);
                values.put(MediaStore.Downloads.MIME_TYPE, mime);
                values.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
                Uri uri = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                if (uri == null) throw new IllegalStateException("Tidak bisa membuat berkas");
                try (OutputStream o = getContentResolver().openOutputStream(uri)) { o.write(bytes); }
                runOnUiThread(() -> Toast.makeText(MainActivity.this, "Tersimpan di Download: " + fname, Toast.LENGTH_LONG).show());
            } catch (final Exception e) {
                runOnUiThread(() -> Toast.makeText(MainActivity.this, "Gagal menyimpan: " + e.getMessage(), Toast.LENGTH_LONG).show());
            }
        }

        @JavascriptInterface
        public void fail(final String msg) {
            runOnUiThread(() -> Toast.makeText(MainActivity.this, "Unduhan gagal: " + msg, Toast.LENGTH_LONG).show());
        }
    }
}
