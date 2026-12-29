package org.dsd.monitor;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.os.Bundle;
import android.os.Handler;
import android.os.SystemClock;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.widget.*;

import org.json.JSONArray;
import org.json.JSONObject;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.*;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import javax.net.ssl.*;

public class MainActivity extends Activity {
    private static final int LOG = 21, CA = 22, LIVE = 1, LOCAL = 2, DEMO = 3;
    private static final int INK = 0xff142a2b, TEAL = 0xff006b60, MUTED = 0xff47615f;
    private static final int OK_COLOR = 0xff2ea043, WARN_COLOR = 0xffd29922, FAULT_COLOR = 0xffd93025, IDLE_COLOR = 0xff6e7681;
    private static final String DEFAULT_HOST = "https://10.42.0.1:8765";
    private static final int FRESH_MS = 100;
    private static final int LIVE_FRESH_MS = 500;
    private final Handler ui = new Handler();
    private final ExecutorService network = Executors.newSingleThreadExecutor();
    private final ExecutorService files = Executors.newSingleThreadExecutor();
    private final LinearLayout[] wheelCards = new LinearLayout[3];
    private final TextView[] wheelHeaders = new TextView[3], wheelValues = new TextView[3], wheelHealth = new TextView[3];
    private final Dial[] dials = new Dial[3];
    private TextView badge, status, origin, clock, certificate, healthBadge, alertBanner;
    private EditText address;
    private Button play, demoBtn;
    private AlertDialog connectionSettings;
    private OpponentNotes opponentNotes;
    private TextView canTile, speedTile, batteryTile, sequenceTile, expandedText;
    private AlertDialog expanded, picker;
    private String expandedKey = "", catalogSource = "";
    private SequenceCatalog catalog = SequenceCatalog.empty();
    private int draft = -1;
    private boolean batterySupported;
    private boolean healthSupported;
    private boolean demoFault;
    private long demoStarted;
    private static final int ODOM = 3, BATTERY = 4;
    private List<Frame> frames = Collections.emptyList();
    private final Frame[] current = new Frame[5];
    private HealthState currentHealth = new HealthState();
    private int mode = LOCAL, index, networkGeneration, fileGeneration;
    private long position, started, duration, lastResponse = -1;
    private boolean active, playing, fetching;
    private String logName = "同梱サンプル";

    private static class Frame {
        long at, age;
        int wheel;
        boolean fresh;
        double steer, speed;
        double vx = Double.NaN, vy = Double.NaN, omega = Double.NaN;
        double volts = Double.NaN, amps = Double.NaN, watts = Double.NaN, soc = Double.NaN;
        String battWarning = "", battPortsText = "";
        // Per-wheel health fields (optional)
        String level = "idle", errorsText = "";
        double m1A = Double.NaN, m2A = Double.NaN, peakA = Double.NaN, busV = Double.NaN, hz = Double.NaN;
        int tempC = -1, gaps = 0, cTec = -1, cRec = -1, mTec = -1, mRec = -1;
        boolean busOff;
        String boot;
        long sequence;
    }

    private static class HealthState {
        String overall = "IDLE";
        String alertsSummary = "";
        boolean hasFault;
        boolean centralFresh;
        int motorEn = -1, estopN = -1, usbFaultN = -1;
        boolean canReady;
        String psrState = "--", lec = "--", dlec = "--";
        double rxHz = Double.NaN, odomHz = Double.NaN;
        int dropped, overruns, odomGaps, odomErrors;
        String eventsText = "イベントなし";
    }

    private class Dial extends View {
        private final Paint pen = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path arrow = new Path();
        private double radians = Double.NaN;
        Dial() {
            super(MainActivity.this);
            setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            arrow.moveTo(0, -16); arrow.lineTo(-5, -5); arrow.lineTo(5, -5); arrow.close();
        }
        void setAngle(double value) {
            if (Double.compare(value, radians) != 0) { radians = value; invalidate(); }
        }
        @Override protected void onDraw(Canvas canvas) {
            canvas.save();
            canvas.translate(getWidth() / 2f, getHeight() / 2f);
            float scale = Math.min(getWidth(), getHeight()) / 50f; canvas.scale(scale, scale);
            pen.setStyle(Paint.Style.FILL); pen.setColor(0xffedf3f0); canvas.drawCircle(0, 0, 22, pen);
            pen.setStyle(Paint.Style.STROKE); pen.setStrokeWidth(1); pen.setColor(0xff92aba5);
            canvas.drawCircle(0, 0, 20, pen); canvas.drawLine(0, -20, 0, -17, pen);
            if (Double.isFinite(radians)) {
                canvas.rotate((float) -Math.toDegrees(radians));
                pen.setColor(TEAL); pen.setStrokeWidth(3); canvas.drawLine(0, 12, 0, -7, pen);
                pen.setStyle(Paint.Style.FILL); canvas.drawPath(arrow, pen);
            } else {
                pen.setStyle(Paint.Style.FILL); pen.setColor(MUTED); pen.setTextAlign(Paint.Align.CENTER);
                pen.setTextSize(18); canvas.drawText("?", 0, 6, pen);
            }
            canvas.restore();
        }
    }

    private int dp(int n) { return Math.round(getResources().getDisplayMetrics().density * n); }
    private TextView label(LinearLayout box, String s, int size, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s); t.setTextColor(color); t.setTextSize(size);
        if (bold) t.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        box.addView(t); return t;
    }
    private GradientDrawable cardBg(int fill, int strokeColor, int strokeDp) {
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(fill);
        bg.setCornerRadius(dp(12));
        if (strokeDp > 0) bg.setStroke(dp(strokeDp), strokeColor);
        return bg;
    }
    private LinearLayout column(LinearLayout box, int color, int spacing) {
        LinearLayout p = new LinearLayout(this); p.setOrientation(LinearLayout.VERTICAL);
        p.setBackground(cardBg(color, 0, 0));
        p.setPadding(dp(spacing), dp(spacing), dp(spacing), dp(spacing));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2); lp.topMargin = dp(6); box.addView(p, lp);
        return p;
    }
    private Button button(LinearLayout box, String s, View.OnClickListener listener) {
        Button b = new Button(this); b.setText(s); b.setAllCaps(false); b.setOnClickListener(listener);
        box.addView(b); return b;
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        ConnectivityManager cm = getSystemService(ConnectivityManager.class);
        NetworkRequest wifi = new NetworkRequest.Builder()
                .addTransportType(NetworkCapabilities.TRANSPORT_WIFI).build();
        cm.registerNetworkCallback(wifi, wifiObserver);
        getWindow().setStatusBarColor(INK); getWindow().setNavigationBarColor(INK);
        ScrollView sc = new ScrollView(this); sc.setFillViewport(true); sc.setBackgroundColor(0xffedf3f0);
        LinearLayout root = new LinearLayout(this); root.setOrientation(LinearLayout.VERTICAL); root.setPadding(dp(14), 0, dp(14), dp(6));
        root.setFocusableInTouchMode(true); sc.addView(root); setContentView(sc);
        if (android.os.Build.VERSION.SDK_INT >= 35) {
            sc.setOnApplyWindowInsetsListener((v, insets) -> {
                v.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                        insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom()); return insets;
            });
        }

        // Top header bar
        LinearLayout head = column(root, INK, 9);
        head.setOrientation(LinearLayout.HORIZONTAL);
        head.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout title = new LinearLayout(this);
        title.setOrientation(LinearLayout.VERTICAL);
        head.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        badge = label(title, "ログ再生", 11, 0xff89e1ca, true);
        label(title, "機体正常性モニター", 20, Color.WHITE, true);
        LinearLayout source = new LinearLayout(this);
        source.setOrientation(LinearLayout.VERTICAL);
        head.addView(source, new LinearLayout.LayoutParams(0, -2, 1.2f));
        status = label(source, "読み込み中", 14, Color.WHITE, true);
        origin = label(source, "同梱サンプル", 11, 0xffc3d6d2, false);
        clock = label(head, "", 12, 0xffc3d6d2, false);
        healthBadge = new TextView(this);
        healthBadge.setText("IDLE");
        healthBadge.setTextColor(Color.WHITE);
        healthBadge.setTextSize(13);
        healthBadge.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        healthBadge.setPadding(dp(12), dp(6), dp(12), dp(6));
        healthBadge.setBackground(cardBg(IDLE_COLOR, 0, 0));
        healthBadge.setOnClickListener(v -> expand("health", "正常性・異常イベント履歴"));
        LinearLayout.LayoutParams hlp = new LinearLayout.LayoutParams(-2, -2);
        hlp.leftMargin = dp(10);
        head.addView(healthBadge, hlp);

        // Alert banner (hidden when healthy)
        alertBanner = new TextView(this);
        alertBanner.setTextColor(Color.WHITE);
        alertBanner.setTextSize(13);
        alertBanner.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        alertBanner.setPadding(dp(12), dp(6), dp(12), dp(6));
        alertBanner.setVisibility(View.GONE);
        alertBanner.setOnClickListener(v -> expand("health", "正常性・異常イベント履歴"));
        LinearLayout.LayoutParams alp = new LinearLayout.LayoutParams(-1, -2);
        alp.topMargin = dp(6);
        root.addView(alertBanner, alp);

        // 3 Drive unit cards side by side
        LinearLayout wheels = new LinearLayout(this);
        root.addView(wheels, new LinearLayout.LayoutParams(-1, -2, 1));
        for (int i = 0; i < 3; i++) {
            LinearLayout card = column(wheels, Color.WHITE, 10);
            wheelCards[i] = card;
            LinearLayout.LayoutParams cell = new LinearLayout.LayoutParams(0, -1, 1);
            cell.topMargin = dp(6);
            if (i > 0) cell.leftMargin = dp(8);
            card.setLayoutParams(cell);
            final int wheel = i;
            card.setFocusable(true); card.setOnClickListener(v -> expand("wheel" + wheel, "駆動ユニット " + (wheel + 1)));
            wheelHeaders[i] = label(card, "", 13, TEAL, true);
            LinearLayout reading = new LinearLayout(this);
            reading.setGravity(Gravity.CENTER_VERTICAL);
            card.addView(reading, new LinearLayout.LayoutParams(-1, -2, 1));
            dials[i] = new Dial();
            reading.addView(dials[i], new LinearLayout.LayoutParams(dp(74), dp(74)));
            LinearLayout measures = new LinearLayout(this);
            measures.setPadding(dp(6), 0, 0, 0);
            measures.setOrientation(LinearLayout.VERTICAL);
            reading.addView(measures, new LinearLayout.LayoutParams(0, -2, 1));
            wheelValues[i] = label(measures, "", 18, INK, true);
            wheelHealth[i] = label(card, "", 12, MUTED, false);
        }

        // Overview tiles row
        LinearLayout overview = new LinearLayout(this); root.addView(overview);
        canTile = tile(overview, "CAN バス", () -> expand("can", "CAN バス健全性・中央基板 V2"));
        batteryTile = tile(overview, "バッテリー", () -> expand("battery", "バッテリー (INA228 J511/J512)"));
        speedTile = tile(overview, "車体速度", () -> expand("speed", "車体速度 · F405 ODOM"));
        sequenceTile = tile(overview, "次のシーケンス", this::selectSequence);
        TextView opponentTile = tile(overview, "相手機の観察", () -> opponentNotes.open());
        opponentNotes = new OpponentNotes(this, opponentTile);

        // Bottom control bar
        LinearLayout controls = new LinearLayout(this);
        controls.setPadding(0, dp(6), 0, 0);
        root.addView(controls);
        play = button(controls, "再生", v -> togglePlayback());
        demoBtn = button(controls, "正常性デモ", v -> startHealthDemo());
        button(controls, "ログを開く", v -> pick(LOG));
        button(controls, "同梱サンプル", v -> load(null, "同梱サンプル"));
        button(controls, "接続設定", v -> connectionSettings.show());
        for (int i = 0; i < controls.getChildCount(); i++) {
            controls.getChildAt(i).setLayoutParams(new LinearLayout.LayoutParams(0, -2, 1));
        }

        // Connection settings dialog
        ScrollView settingsScroll = new ScrollView(this);
        LinearLayout settings = new LinearLayout(this);
        settings.setOrientation(LinearLayout.VERTICAL);
        settings.setPadding(dp(20), dp(8), dp(20), dp(8));
        settingsScroll.addView(settings);
        connectionSettings = new AlertDialog.Builder(this).setTitle("機体LANの接続設定")
                .setView(settingsScroll).setNegativeButton("閉じる", null).create();
        label(settings, "mini PC のアドレス (serve.py --central-v2 対応)", 14, INK, true);
        address = new EditText(this); address.setSingleLine(true); address.setInputType(17);
        address.setText(getPreferences(0).getString("address", DEFAULT_HOST)); settings.addView(address);
        certificate = label(settings, "", 13, MUTED, false); showCertificate();
        button(settings, "CA証明書を選択", v -> pick(CA));
        button(settings, "端末標準の証明書に戻す", v -> {
            getPreferences(0).edit().remove("ca").apply(); showCertificate(); disconnect("証明書設定を変更しました");
        });
        button(settings, "監視に接続", v -> connect());
        button(settings, "監視を切断", v -> disconnect("切断しました"));
        draw(0); load(null, "同梱サンプル");
    }

    private TextView tile(LinearLayout row, String name, Runnable open) {
        LinearLayout box = column(row, Color.WHITE, 7);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, -2, 1);
        lp.topMargin = dp(6); if (row.getChildCount() > 1) lp.leftMargin = dp(6);
        box.setLayoutParams(lp); box.setFocusable(true); box.setOnClickListener(v -> open.run());
        label(box, name, 11, TEAL, true); return label(box, "—", 15, INK, true);
    }

    private void expand(String key, String title) {
        expandedKey = key; expandedText = new TextView(this); expandedText.setPadding(dp(22), dp(8), dp(22), dp(12));
        expandedText.setTextColor(INK); expandedText.setTextSize(17);
        expanded = new AlertDialog.Builder(this).setTitle(title).setView(expandedText)
                .setPositiveButton("閉じる", null).create();
        expanded.setOnDismissListener(d -> { expanded = null; expandedText = null; expandedKey = ""; });
        expanded.show(); draw(mode == LOCAL ? position : SystemClock.elapsedRealtime());
    }

    private void setCatalog(String source, SequenceCatalog next) {
        if (catalogSource.equals(source) && catalog.sameAs(next)) return;
        if (picker != null) picker.dismiss(); catalog = next; catalogSource = source; draft = -1;
    }

    private void selectSequence() {
        if (catalog.size() == 0) { toast("この入力には選択できるシーケンスがありません"); return; }
        String[] choices = new String[catalog.size() + 1]; choices[0] = "選択を解除";
        for (int i = 0; i < catalog.size(); i++) choices[i + 1] = catalog.label(i) + "　" + catalog.description(i);
        picker = new AlertDialog.Builder(this).setTitle("次のシーケンス案 · 端末内の下書き")
            .setSingleChoiceItems(choices, draft + 1, (d, item) -> {
                draft = item - 1; d.dismiss(); draw(mode == LOCAL ? position : SystemClock.elapsedRealtime());
            }).setNegativeButton("閉じる", null).create();
        picker.setOnDismissListener(d -> picker = null); picker.show();
    }

    private void pick(int code) {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
        startActivityForResult(intent, code);
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (result != RESULT_OK || data == null || data.getData() == null) return;
        Uri uri = data.getData();
        if (request == LOG) load(uri, "端末のログ");
        if (request == CA) importCertificate(uri);
    }

    private void showCertificate() {
        certificate.setText(getPreferences(0).contains("ca") ? "認証 · アプリ専用CA" : "認証 · 端末の信頼済みCA");
    }

    private static byte[] limited(InputStream in, int limit) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream(); byte[] buf = new byte[4096]; int n;
        while ((n = in.read(buf)) != -1) {
            if (out.size() + n > limit) throw new IOException("ファイルが大きすぎます");
            out.write(buf, 0, n);
        }
        return out.toByteArray();
    }

    private static X509Certificate parseCa(byte[] data) throws Exception {
        X509Certificate cert = (X509Certificate) CertificateFactory.getInstance("X.509")
                .generateCertificate(new ByteArrayInputStream(data)); cert.checkValidity();
        if (cert.getBasicConstraints() < 0) throw new IOException("CA証明書を選んでください");
        return cert;
    }

    private void importCertificate(Uri uri) {
        files.execute(() -> {
            try (InputStream in = getContentResolver().openInputStream(uri)) {
                X509Certificate cert = parseCa(limited(in, 65536));
                String encoded = Base64.encodeToString(cert.getEncoded(), Base64.NO_WRAP);
                ui.post(() -> {
                    if (isDestroyed() || isFinishing()) return;
                    new AlertDialog.Builder(this).setTitle("このCAを監視接続に使いますか")
                        .setMessage(cert.getSubjectX500Principal().getName()).setNegativeButton("戻る", null)
                        .setPositiveButton("使用する", (d, w) -> {
                            getPreferences(0).edit().putString("ca", encoded).apply();
                            showCertificate(); disconnect("証明書を設定しました");
                        }).show();
                });
            } catch (Exception e) { ui.post(() -> toast("証明書を開けません · " + reason(e))); }
        });
    }

    private void toast(String msg) { if (!isDestroyed()) Toast.makeText(this, msg, Toast.LENGTH_LONG).show(); }
    private static String reason(Exception e) { return e.getLocalizedMessage() == null ? e.getClass().getSimpleName() : e.getLocalizedMessage(); }
    private static double number(JSONObject data, String key) {
        Object x = data.opt(key);
        return x instanceof Number && Double.isFinite(((Number) x).doubleValue()) ? ((Number) x).doubleValue() : Double.NaN;
    }
    private static int integer(JSONObject data, String key, int fallback) {
        Object x = data.opt(key);
        return x instanceof Number ? ((Number) x).intValue() : fallback;
    }

    private static Frame frame(JSONObject data, String id, long at) throws Exception {
        Frame f = observation(data, at); f.wheel = data.getInt(id) - 1;
        if (f.wheel < 0 || f.wheel >= 3) throw new IOException("不明なユニット");
        f.steer = number(data, "steer_rad"); f.speed = number(data, "wheel_rad_s");
        f.level = data.optString("level", f.fresh ? "ok" : "idle");
        f.hz = number(data, "hz");
        f.m1A = number(data, "m1_current_a");
        f.m2A = number(data, "m2_current_a");
        f.peakA = number(data, "peak_current_a");
        f.busV = number(data, "bus_voltage_v");
        f.tempC = integer(data, "temp_c", -1);
        f.gaps = integer(data, "gaps", 0);
        f.cTec = integer(data, "central_tec", -1);
        f.cRec = integer(data, "central_rec", -1);
        f.mTec = integer(data, "c620_tec", -1);
        f.mRec = integer(data, "c620_rec", -1);
        f.busOff = data.optBoolean("busoff", false);
        JSONArray errs = data.optJSONArray("errors");
        if (errs != null && errs.length() > 0) {
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < errs.length(); i++) {
                if (i > 0) sb.append(", ");
                sb.append(errs.optString(i));
            }
            f.errorsText = sb.toString();
        }
        return f;
    }

    private static Frame observation(JSONObject data, long at) {
        Frame f = new Frame(); f.at = at;
        Object raw = data.opt("age_ms");
        f.age = raw instanceof Integer || raw instanceof Long ? ((Number) raw).longValue() : -1;
        f.fresh = Boolean.TRUE.equals(data.opt("fresh")); return f;
    }

    private static Frame chassis(JSONObject data, long at, boolean raw) {
        if (data == null) return null;
        Frame f = observation(data, at); f.wheel = ODOM;
        Object bits = data.opt("sample_validity");
        long mask = !raw ? 56 : bits instanceof Integer || bits instanceof Long ? ((Number) bits).longValue() : 0;
        if ((mask & 8) != 0) f.vx = number(data, "vx_mps");
        if ((mask & 16) != 0) f.vy = number(data, "vy_mps");
        if ((mask & 32) != 0) f.omega = number(data, "omega_rad_s");
        return f;
    }

    private static Frame battery(JSONObject data, long at) {
        if (data == null || !Boolean.TRUE.equals(data.opt("supported"))) return null;
        Frame f = observation(data, at); f.wheel = BATTERY;
        f.volts = number(data, "voltage_v"); f.amps = number(data, "current_a");
        f.watts = number(data, "power_w"); f.soc = number(data, "soc_pct");
        f.battWarning = data.isNull("warning") ? "" : data.optString("warning", "");
        if (f.volts < 0) f.volts = Double.NaN;
        if (f.soc < 0 || f.soc > 100) f.soc = Double.NaN;
        JSONArray ports = data.optJSONArray("ports");
        if (ports != null && ports.length() > 0) {
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < ports.length(); i++) {
                JSONObject p = ports.optJSONObject(i);
                if (p == null) continue;
                if (sb.length() > 0) sb.append("\n");
                boolean ok = p.optBoolean("valid");
                sb.append(p.optString("port", "PORT")).append(": ");
                if (ok) {
                    sb.append(String.format(Locale.JAPAN, "%.2f V / %.2f A (%.1f W)",
                            number(p, "voltage_v"), number(p, "current_a"), number(p, "power_w")));
                } else {
                    sb.append(p.optString("status", "無効"));
                }
                sb.append("  err=").append(p.optInt("errors", 0));
            }
            f.battPortsText = sb.toString();
        }
        return f;
    }

    private static HealthState parseHealth(JSONObject h) {
        HealthState hs = new HealthState();
        if (h == null) return hs;
        hs.overall = h.optString("overall", "IDLE");
        JSONArray alerts = h.optJSONArray("alerts");
        if (alerts != null && alerts.length() > 0) {
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < alerts.length(); i++) {
                JSONObject a = alerts.optJSONObject(i);
                if (a == null) continue;
                if ("fault".equals(a.optString("level"))) hs.hasFault = true;
                if (sb.length() > 0) sb.append("  /  ");
                sb.append(a.optString("text", a.optString("code", "")));
            }
            hs.alertsSummary = sb.toString();
        }
        JSONObject c = h.optJSONObject("central");
        if (c != null) {
            hs.centralFresh = c.optBoolean("fresh");
            hs.motorEn = integer(c, "motor_en", -1);
            hs.estopN = integer(c, "estop_n", -1);
            hs.usbFaultN = integer(c, "usb_fault_n", -1);
            hs.canReady = c.optBoolean("can_ready");
            hs.psrState = c.optString("psr_state", "--");
            hs.lec = c.optString("lec", "--");
            hs.dlec = c.optString("dlec", "--");
            hs.rxHz = number(c, "rx_hz");
            hs.dropped = c.optInt("dropped", 0);
            hs.overruns = c.optInt("overrun_events", 0);
        }
        JSONObject oh = h.optJSONObject("odom_health");
        if (oh != null) {
            hs.odomHz = number(oh, "hz");
            hs.odomGaps = oh.optInt("gaps", 0);
            hs.odomErrors = oh.optInt("errors", 0);
        }
        JSONArray evs = h.optJSONArray("events");
        if (evs != null && evs.length() > 0) {
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < Math.min(10, evs.length()); i++) {
                JSONObject ev = evs.optJSONObject(i);
                if (ev == null) continue;
                if (sb.length() > 0) sb.append("\n");
                sb.append(ev.optString("ts", "")).append(" [").append(ev.optString("category", "")).append("] ")
                  .append(ev.optString("message", ""));
            }
            hs.eventsText = sb.toString();
        }
        return hs;
    }

    private void startHealthDemo() {
        if (mode == DEMO) {
            demoFault = !demoFault;
            toast(demoFault ? "異常シミュレーション ON" : "異常シミュレーション OFF");
            tickDemo();
            return;
        }
        disconnectNetwork();
        fileGeneration++;
        playing = false;
        mode = DEMO;
        demoFault = false;
        demoStarted = SystemClock.elapsedRealtime();
        batterySupported = true;
        healthSupported = true;
        badge.setText("正常性デモ");
        status.setText("端末内シミュレーション中 (再タップで異常切替)");
        origin.setText("Central V2 + INA228 模擬");
        tickDemo();
    }

    private void tickDemo() {
        long now = SystemClock.elapsedRealtime();
        double t = (now - demoStarted) / 1000.0;
        for (int i = 0; i < 3; i++) {
            Frame f = new Frame();
            f.at = now; f.age = 12; f.wheel = i; f.fresh = true;
            f.steer = Math.toRadians(25.0 * Math.sin(t * 0.9 + (i + 1) * 2.1));
            double rpm = 180.0 * Math.sin(t * 0.5);
            f.speed = rpm * Math.PI / 30.0;
            double load = Math.abs(Math.sin(t * 0.5 + (i + 1) * 0.7));
            f.m1A = (4.2 + 5.5 * load) * (demoFault && i == 1 ? 1.8 : 1.0);
            f.m2A = -(3.8 + 4.8 * load);
            f.peakA = Math.max(Math.abs(f.m1A), Math.abs(f.m2A));
            f.busV = (demoFault ? 21.2 : 24.35) - f.m1A * 0.025;
            f.tempC = (demoFault && i == 1) ? 78 : (38 + (i + 1) * 3 + (int) (load * 6));
            f.hz = 200.0;
            f.cTec = (demoFault && i == 1) ? 112 : 0; f.cRec = 0;
            f.mTec = (demoFault && i == 1) ? 48 : 0; f.mRec = 0;
            f.errorsText = (demoFault && i == 1) ? "M1_TIMEOUT, OVER_TEMP" : "";
            f.level = (demoFault && i == 1) ? "fault" : "ok";
            current[i] = f;
        }
        Frame odom = new Frame();
        odom.at = now; odom.age = 18; odom.wheel = ODOM; odom.fresh = true;
        odom.vx = 0.55 * Math.sin(t * 0.5); odom.vy = 0.25 * Math.cos(t * 0.4); odom.omega = 0.14 * Math.cos(t * 0.3);
        current[ODOM] = odom;

        Frame batt = new Frame();
        batt.at = now; batt.age = 80; batt.wheel = BATTERY; batt.fresh = true;
        batt.volts = demoFault ? 21.35 : 24.42;
        batt.amps = 16.3 + 11.0 * Math.abs(Math.sin(t * 0.5));
        batt.watts = batt.volts * batt.amps;
        batt.soc = demoFault ? 12 : 82;
        batt.battWarning = demoFault ? "low" : "normal";
        batt.battPortsText = String.format(Locale.JAPAN,
                "J511: %.2f V / %.2f A (%.1f W)  err=0\nJ512: %.2f V / %.2f A (%.1f W)  err=0",
                batt.volts, batt.amps * 0.52, batt.watts * 0.52,
                batt.volts + 0.06, batt.amps * 0.48, batt.watts * 0.48);
        current[BATTERY] = batt;

        HealthState hs = new HealthState();
        hs.centralFresh = true; hs.canReady = true; hs.motorEn = demoFault ? 0 : 1;
        hs.estopN = 0; hs.usbFaultN = 1;
        hs.psrState = demoFault ? "WARNING" : "OK";
        hs.lec = demoFault ? "ACK_ERR" : "NO_ERROR"; hs.dlec = "NO_ERROR";
        hs.rxHz = 610.0; hs.dropped = demoFault ? 2 : 0; hs.overruns = 0;
        hs.odomHz = 100.0; hs.odomGaps = 0; hs.odomErrors = 0;
        hs.overall = demoFault ? "FAULT" : "HEALTHY";
        hs.hasFault = demoFault;
        hs.alertsSummary = demoFault ? "ID2 エラー: M1_TIMEOUT / ID2 過熱 78°C / バッテリー電圧 LOW" : "";
        hs.eventsText = demoFault
                ? "[DEMO] 異常シミュレーション ON\n[U2_ERR] ID2 M1_TIMEOUT / 78°C\n[BATT_LOW] 21.35V (12%)"
                : "[DEMO] 正常動作中 (CAN OK / 24.4V)";
        currentHealth = hs;
        draw(now);
    }

    private static String recordLine(BufferedReader reader) throws IOException {
        StringBuilder line = new StringBuilder();
        int c;
        while ((c = reader.read()) != -1 && c != '\n') {
            if (line.length() >= 8192) throw new IOException("ログの1行が長すぎます");
            line.append((char) c);
        }
        return c == -1 && line.length() == 0 ? null : line.toString();
    }

    private static void checkMonitor(JSONObject rx) throws IOException {
        String type = rx.optString("type");
        if ((rx.has("motor_en") || "drive_state".equals(type) || "central_state".equals(type) || "hello".equals(type))
                && !Integer.valueOf(0).equals(rx.opt("motor_en"))) throw new IOException("出力禁止モニターのログを選んでください");
        if (rx.has("output_permitted") && !Boolean.FALSE.equals(rx.opt("output_permitted")))
            throw new IOException("出力許可を含むログです");
        if ("central_state".equals(type) && (!"OUTPUT_DISABLED".equals(rx.optString("state"))
                || !Boolean.FALSE.equals(rx.opt("output_permitted")) || !Integer.valueOf(0).equals(rx.opt("selftest"))))
            throw new IOException("中央モニターの状態が不正です");
    }

    private static Frame replayFrame(JSONObject rx, long at, Frame[] previous) throws Exception {
        boolean odom = "odom_state".equals(rx.optString("type"));
        if (odom && rx.getInt("unit_id") != 4) throw new IOException("不明なODOMユニット");
        Frame f = odom ? chassis(rx, at, true) : frame(rx, "unit_id", at);
        String boot = rx.optString("boot");
        Object seq = rx.opt("sequence");
        boolean identified = boot.matches("[0-9a-f]{16}") && !boot.equals("0000000000000000")
                && (seq instanceof Long || seq instanceof Integer) && ((Number) seq).longValue() >= 0 && ((Number) seq).longValue() <= 0xffffffffL;
        f.boot = identified ? boot : null; f.sequence = identified ? ((Number) seq).longValue() : -1;
        f.fresh &= identified && Integer.valueOf(1).equals(rx.opt("v")) && f.age >= 0
                && !Boolean.TRUE.equals(rx.opt("expired")) && !Boolean.FALSE.equals(rx.opt("seen"));
        Frame old = previous[f.wheel];
        if (old != null && f.boot != null && f.boot.equals(old.boot)) {
            long delta = (f.sequence - old.sequence) & 0xffffffffL;
            if (delta >= 0x80000000L) return null;
            if (delta == 0) {
                f.fresh &= old.fresh;
                if (old.age >= 0) f.age = Math.max(f.age, old.age + (f.at - old.at));
                f.steer = old.steer; f.speed = old.speed;
                f.vx = old.vx; f.vy = old.vy; f.omega = old.omega;
            }
        }
        previous[f.wheel] = f; return f;
    }

    private void load(Uri uri, String name) {
        disconnectNetwork(); mode = LOCAL; playing = false; int generation = ++fileGeneration;
        frames = Collections.emptyList(); Arrays.fill(current, null); index = 0; duration = 0; position = 0; logName = name;
        healthSupported = false; currentHealth = new HealthState();
        badge.setText("ログ再生"); status.setText("読み込み中"); origin.setText(name); draw(0);
        files.execute(() -> {
            try (InputStream in = uri == null ? getAssets().open("example.jsonl") : getContentResolver().openInputStream(uri);
                 BufferedReader br = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8))) {
                List<Frame> result = new ArrayList<>(); String line; double first = Double.NaN, last = 0; long chars = 0;
                Frame[] previous = new Frame[4];
                while ((line = recordLine(br)) != null) {
                    chars += line.length() + 1;
                    if (chars > 64L * 1024 * 1024 || result.size() > 300000) throw new IOException("ログが大きすぎます");
                    if (line.trim().isEmpty()) continue;
                    JSONObject record = new JSONObject(line);
                    if (!record.has("rx")) continue;
                    double time = record.getDouble("host_s");
                    if (!Double.isFinite(time) || (!Double.isNaN(first) && time < last)) throw new IOException("ログの時刻が不正です");
                    if (Double.isNaN(first)) first = time; last = time;
                    JSONObject rx = record.optJSONObject("rx");
                    if (rx == null) throw new IOException("受信データを読めません");
                    checkMonitor(rx);
                    if ("drive_state".equals(rx.optString("type")) || "odom_state".equals(rx.optString("type"))) {
                        Frame f = replayFrame(rx, Math.round((time - first) * 1000), previous);
                        if (f != null) result.add(f);
                    }
                }
                if (result.isEmpty()) throw new IOException("駆動またはODOM状態を含むmonitor JSONLを選んでください");
                SequenceCatalog available = uri == null ? SequenceCatalog.demo(getAssets().open("sequence-demo.json")) : SequenceCatalog.empty();
                final long total = Math.round((last - first) * 1000);
                ui.post(() -> {
                    if (generation != fileGeneration || isDestroyed()) return;
                    setCatalog("local-" + generation, available); frames = result; duration = total; status.setText("再生できます"); startPlayback();
                });
            } catch (Exception e) { ui.post(() -> { if (generation == fileGeneration && !isDestroyed()) { status.setText("読み込み失敗 · " + reason(e)); draw(0); } }); }
        });
    }

    private void startPlayback() {
        if (!active) { status.setText("一時停止"); draw(position); return; }
        if (index >= frames.size() && position >= duration) { Arrays.fill(current, null); index = 0; position = 0; }
        started = SystemClock.elapsedRealtime() - position; playing = true;
        status.setText("記録した時刻に沿って再生中"); tickPlayback();
    }

    private void togglePlayback() {
        if (mode != LOCAL || frames.isEmpty()) return;
        if (playing) { position = Math.min(duration, SystemClock.elapsedRealtime() - started); playing = false; status.setText("一時停止"); tickPlayback(); }
        else startPlayback();
    }

    private void tickPlayback() {
        if (playing) position = Math.min(duration, SystemClock.elapsedRealtime() - started);
        while (index < frames.size() && frames.get(index).at <= position) { Frame f = frames.get(index++); current[f.wheel] = f; }
        if (playing && position >= duration) { playing = false; status.setText("再生終了"); }
        draw(position);
    }

    private static long age(Frame f, long now) {
        return f == null || f.age < 0 ? -1 : f.age + Math.max(0, now - f.at);
    }

    private static String metric(double value, String unit) {
        return Double.isFinite(value) ? String.format(Locale.JAPAN, "%.2f %s", value, unit) : "—";
    }

    private int overallColor(String overall) {
        if ("FAULT".equals(overall)) return FAULT_COLOR;
        if ("WARN".equals(overall)) return WARN_COLOR;
        if ("HEALTHY".equals(overall)) return OK_COLOR;
        return IDLE_COLOR;
    }

    private void overview(long now) {
        int freshLimit = (mode == LOCAL) ? FRESH_MS : LIVE_FRESH_MS;
        Frame p = current[ODOM], battery = current[BATTERY]; long ms = age(p, now);
        boolean seen = p != null && p.fresh && ms >= 0 && ms < freshLimit;
        double vx = seen ? p.vx : Double.NaN, vy = seen ? p.vy : Double.NaN, omega = seen ? p.omega : Double.NaN;
        String speed = metric(Math.hypot(vx, vy), "m/s");
        speedTile.setText(speed);

        boolean valid = battery != null && battery.fresh && age(battery, now) >= 0 && age(battery, now) < 3500;
        String voltage = metric(valid ? battery.volts : Double.NaN, "V");
        String currentStr = metric(valid ? battery.amps : Double.NaN, "A");
        String soc = valid && Double.isFinite(battery.soc) ? String.format(Locale.JAPAN, "%.0f%%", battery.soc) : "—";
        String power;
        if (!batterySupported) power = "未対応";
        else if (!valid) power = "受信待ち";
        else if (Double.isFinite(battery.amps)) power = String.format(Locale.JAPAN, "%.1fV %.1fA", battery.volts, battery.amps);
        else if (Double.isFinite(battery.soc)) power = String.format(Locale.JAPAN, "%.1fV (%s)", battery.volts, soc);
        else power = voltage;
        batteryTile.setText(power);
        batteryTile.setTextColor(valid && "critical".equals(battery.battWarning) ? FAULT_COLOR
                : valid && "low".equals(battery.battWarning) ? WARN_COLOR : INK);

        // CAN tile
        HealthState hs = currentHealth;
        if (!healthSupported) {
            canTile.setText("未配信");
            canTile.setTextColor(MUTED);
        } else if (!hs.centralFresh) {
            canTile.setText("受信待ち");
            canTile.setTextColor(MUTED);
        } else if (hs.estopN == 1 || "BUS_OFF".equals(hs.psrState)) {
            canTile.setText(hs.estopN == 1 ? "ESTOP" : "BUS-OFF");
            canTile.setTextColor(FAULT_COLOR);
        } else {
            String rate = Double.isFinite(hs.rxHz) ? String.format(Locale.JAPAN, "%.0fHz", hs.rxHz) : "";
            canTile.setText(hs.psrState + " " + rate);
            canTile.setTextColor("OK".equals(hs.psrState) && hs.dropped == 0 ? OK_COLOR : WARN_COLOR);
        }

        // Top health badge & alert strip
        String ov = healthSupported ? hs.overall : (mode == LOCAL ? "LOG" : "IDLE");
        healthBadge.setText(ov);
        healthBadge.setBackground(cardBg(overallColor(ov), 0, 0));
        if (healthSupported && !hs.alertsSummary.isEmpty()) {
            alertBanner.setText("⚠ " + hs.alertsSummary);
            alertBanner.setBackground(cardBg(hs.hasFault ? FAULT_COLOR : WARN_COLOR, 0, 0));
            alertBanner.setVisibility(View.VISIBLE);
        } else {
            alertBanner.setVisibility(View.GONE);
        }

        sequenceTile.setText(draft >= 0 ? catalog.label(draft) : catalog.size() > 0 ? "候補を選ぶ" : "未配信");
        demoBtn.setText(mode == DEMO ? (demoFault ? "異常解除" : "異常テスト") : "正常性デモ");

        if (expandedText == null) return;
        String body;
        if ("speed".equals(expandedKey)) {
            body = "並進速度　" + speed + "\n前後 vx　" + metric(vx, "m/s") + "\n左右 vy　" + metric(vy, "m/s")
                    + "\n旋回 ω　" + metric(omega, "rad/s")
                    + (healthSupported ? String.format(Locale.JAPAN, "\nODOM Hz　%.0f Hz (欠落 %d / err %d)",
                        Double.isFinite(hs.odomHz) ? hs.odomHz : 0, hs.odomGaps, hs.odomErrors) : "")
                    + "\n" + (ms < 0 ? "ODOM未受信" : seen ? "取得から " + ms + " ms" : "ODOM期限切れ");
        } else if ("battery".equals(expandedKey)) {
            body = batterySupported
                    ? "電圧　" + voltage + "\n合計電流　" + currentStr + "\n残量　" + soc
                        + (battery != null && !battery.battWarning.isEmpty() ? "\n警告状態　" + battery.battWarning : "")
                        + (battery != null && !battery.battPortsText.isEmpty() ? "\n\n" + battery.battPortsText : "")
                        + "\n" + (valid ? "取得から " + age(battery, now) + " ms" : "有効な電池データ待ち")
                    : "この入力はバッテリーの電圧・残量を配信していません。";
        } else if ("can".equals(expandedKey)) {
            body = healthSupported
                    ? "PSR状態　" + hs.psrState + " (LEC=" + hs.lec + " / DLEC=" + hs.dlec + ")"
                        + "\nMOTOR_EN　" + (hs.motorEn == 1 ? "ON" : hs.motorEn == 0 ? "OFF" : "—")
                        + "\nE-STOP　" + (hs.estopN == 0 ? "解除" : hs.estopN == 1 ? "作動中" : "—")
                        + "\nUSB 5V保護　" + (hs.usbFaultN == 1 ? "OK" : hs.usbFaultN == 0 ? "FAULT" : "—")
                        + String.format(Locale.JAPAN, "\n受信レート　%.0f Hz\ndrop / overrun　%d / %d",
                            Double.isFinite(hs.rxHz) ? hs.rxHz : 0, hs.dropped, hs.overruns)
                        + "\n\n【直近イベント】\n" + hs.eventsText
                    : "この入力は Central V2 の CAN 正常性データを配信していません。\nserve.py --central-v2 で接続すると表示されます。";
        } else if ("health".equals(expandedKey)) {
            body = "総合判定: " + ov
                    + (hs.alertsSummary.isEmpty() ? "\n異常なし" : "\n\n【発生中のアラート】\n" + hs.alertsSummary)
                    + "\n\n【イベント履歴】\n" + hs.eventsText;
        } else {
            int unit = expandedKey.charAt(5) - '0';
            Frame f = current[unit];
            StringBuilder sb = new StringBuilder();
            sb.append(wheelHeaders[unit].getText()).append("\n").append(wheelValues[unit].getText());
            if (f != null && (Double.isFinite(f.m1A) || f.tempC >= 0 || f.cTec >= 0)) {
                sb.append("\n\nM1電流: ").append(metric(f.m1A, "A"))
                  .append("\nM2電流: ").append(metric(f.m2A, "A"))
                  .append("\nピーク電流: ").append(metric(f.peakA, "A"))
                  .append("\nバス電圧: ").append(metric(f.busV, "V"))
                  .append("\n最高温度: ").append(f.tempC >= 0 ? f.tempC + " °C" : "—")
                  .append("\n欠落数: ").append(f.gaps);
                if (f.cTec >= 0) {
                    sb.append("\n中央 CAN TEC/REC: ").append(f.cTec).append(" / ").append(f.cRec)
                      .append("\nC620 CAN TEC/REC: ").append(f.mTec).append(" / ").append(f.mRec)
                      .append("\nBus-Off: ").append(f.busOff ? "発生" : "なし");
                }
                if (!f.errorsText.isEmpty()) sb.append("\nエラー: ").append(f.errorsText);
            }
            body = sb.toString();
        }
        expandedText.setText(body);
    }

    private void draw(long now) {
        int freshLimit = (mode == LOCAL) ? FRESH_MS : LIVE_FRESH_MS;
        for (int i = 0; i < 3; i++) {
            Frame f = current[i]; long age = f == null || f.age < 0 ? -1 : f.age + Math.max(0, now - f.at);
            boolean fresh = f != null && f.fresh && age >= 0 && age < freshLimit;
            String state = f == null || age < 0 ? "未受信" : fresh ? "有効" : "期限切れ";
            wheelHeaders[i].setText("UNIT 0" + (i + 1) + "  " + state + (age < 0 ? "" : " · " + age + "ms"));
            boolean isFault = f != null && ("fault".equals(f.level) || f.busOff || !f.errorsText.isEmpty());
            boolean isWarn = f != null && ("warn".equals(f.level) || "stale".equals(f.level));
            wheelHeaders[i].setTextColor(isFault ? FAULT_COLOR : isWarn ? WARN_COLOR : fresh ? TEAL : MUTED);
            wheelCards[i].setBackground(cardBg(Color.WHITE,
                    isFault ? FAULT_COLOR : isWarn ? WARN_COLOR : fresh && healthSupported ? OK_COLOR : 0,
                    isFault ? 3 : (isWarn || (fresh && healthSupported)) ? 2 : 0));

            String steer = fresh && Double.isFinite(f.steer) ? String.format(Locale.JAPAN, "%.1f°", Math.toDegrees(f.steer)) : "—";
            String speed = fresh && Double.isFinite(f.speed) ? String.format(Locale.JAPAN, "%.0f rpm", f.speed * 30 / Math.PI) : "—";
            wheelValues[i].setText("操舵 " + steer + "\n車輪 " + speed);
            dials[i].setAngle(fresh ? f.steer : Double.NaN);

            if (f != null && (Double.isFinite(f.m1A) || f.tempC >= 0 || !f.errorsText.isEmpty())) {
                if (!f.errorsText.isEmpty()) {
                    wheelHealth[i].setText("ERR: " + f.errorsText);
                    wheelHealth[i].setTextColor(FAULT_COLOR);
                } else {
                    String i1 = Double.isFinite(f.m1A) ? String.format(Locale.JAPAN, "%.1f", f.m1A) : "--";
                    String i2 = Double.isFinite(f.m2A) ? String.format(Locale.JAPAN, "%.1f", f.m2A) : "--";
                    String tp = f.tempC >= 0 ? f.tempC + "°C" : "--°C";
                    wheelHealth[i].setText("I: " + i1 + " / " + i2 + " A  ·  " + tp);
                    wheelHealth[i].setTextColor(f.tempC >= 75 ? FAULT_COLOR : f.tempC >= 60 ? WARN_COLOR : MUTED);
                }
            } else {
                wheelHealth[i].setText("");
            }
        }
        overview(now);
        play.setEnabled(mode == LOCAL && !frames.isEmpty());
        play.setText(playing ? "一時停止" : index >= frames.size() && position >= duration && !frames.isEmpty() ? "最初から再生" : "再生");
        if (mode == LOCAL) clock.setText(String.format(Locale.JAPAN, "%.1f / %.1f s", position / 1000d, duration / 1000d));
        else if (mode == DEMO) clock.setText("DEMO");
        else clock.setText(lastResponse < 0 ? "受信待ち" : Math.max(0, now - lastResponse) + " ms前");
    }

    private URL target;
    private boolean connected, resumeMonitoring;
    private long nextPoll;
    private void clearExtras() {
        batterySupported = false;
        healthSupported = false;
        currentHealth = new HealthState();
        setCatalog("", SequenceCatalog.empty());
    }
    private void disconnectNetwork() {
        networkGeneration++; connected = false; fetching = false; lastResponse = -1; clearExtras();
    }
    private void disconnect(String message) {
        if (mode != LIVE) { toast(message); return; }
        disconnectNetwork(); resumeMonitoring = false; Arrays.fill(current, null);
        badge.setText("機体LAN · 切断"); status.setText(message); draw(SystemClock.elapsedRealtime());
    }

    private void connect() {
        try {
            URI base = new URI(address.getText().toString().trim());
            boolean loop = "localhost".equals(base.getHost()) || "127.0.0.1".equals(base.getHost());
            if (base.getHost() == null || base.getUserInfo() != null || base.getQuery() != null || base.getFragment() != null ||
                    !(base.getPath().isEmpty() || "/".equals(base.getPath())) ||
                    !("https".equals(base.getScheme()) || (loop && "http".equals(base.getScheme()))))
                throw new IOException("https://ホスト:ポート を入力してください");
            target = base.resolve("/api/v1/state").toURL();
            getPreferences(0).edit().putString("address", base.toString()).apply();
            fileGeneration++; playing = false; disconnectNetwork(); mode = LIVE; connected = true; nextPoll = 0;
            Arrays.fill(current, null); badge.setText("機体LAN · 接続中");
            status.setText("機体を確認しています"); origin.setText(base.toString()); connectionSettings.dismiss();
            draw(SystemClock.elapsedRealtime()); poll();
        } catch (Exception e) { address.setError(reason(e)); }
    }

    private SSLSocketFactory trustCa(String encoded) throws Exception {
        KeyStore keys = KeyStore.getInstance(KeyStore.getDefaultType()); keys.load(null, null);
        keys.setCertificateEntry("monitor-ca", parseCa(Base64.decode(encoded, Base64.DEFAULT)));
        TrustManagerFactory tm = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()); tm.init(keys);
        SSLContext context = SSLContext.getInstance("TLS"); context.init(null, tm.getTrustManagers(), null);
        return context.getSocketFactory();
    }

    private SSLSocketFactory cachedFactory;
    private String cachedCa;
    private volatile Network robotWifi;
    private final ConnectivityManager.NetworkCallback wifiObserver = new ConnectivityManager.NetworkCallback() {
        @Override public void onAvailable(Network network) { robotWifi = network; }
        @Override public void onLost(Network network) { if (network.equals(robotWifi)) robotWifi = null; }
    };

    private HttpURLConnection openMonitor(URL endpoint) throws IOException {
        String host = endpoint.getHost();
        if (host.equals("127.0.0.1") || host.equals("localhost")) {
            return (HttpURLConnection) endpoint.openConnection();
        }
        Network wifi = robotWifi;
        if (wifi == null) throw new IOException("機体のWi-Fiに接続してください");
        return (HttpURLConnection) wifi.openConnection(endpoint);
    }

    private void poll() {
        if (!connected || !active || fetching) return;
        fetching = true; int generation = networkGeneration; URL destination = target;
        String ca = getPreferences(0).getString("ca", "");
        network.execute(() -> {
            HttpURLConnection c = null; long requested = SystemClock.elapsedRealtime();
            try {
                c = openMonitor(destination); c.setConnectTimeout(1800); c.setReadTimeout(1800);
                c.setUseCaches(false); c.setInstanceFollowRedirects(false); c.setRequestProperty("Accept", "application/json");
                if (c instanceof HttpsURLConnection && !ca.isEmpty()) {
                    if (!ca.equals(cachedCa)) { cachedFactory = trustCa(ca); cachedCa = ca; }
                    ((HttpsURLConnection) c).setSSLSocketFactory(cachedFactory);
                }
                if (c.getResponseCode() != 200) throw new IOException("HTTP " + c.getResponseCode());
                JSONObject data;
                try (InputStream in = c.getInputStream()) {
                    data = new JSONObject(new String(limited(in, 131072), StandardCharsets.UTF_8));
                }
                if (data.getInt("version") != 1) throw new IOException("未対応の監視API");
                String source = data.getString("source"), kind = data.getString("mode"), detail = data.getString("status");
                if (!kind.equals("monitor") && !kind.equals("replay")) throw new IOException("不明な動作モード");
                JSONArray a = data.getJSONArray("wheels"); if (a.length() != 3) throw new IOException("ユニット数が不正です");
                long stamp = SystemClock.elapsedRealtime(); Frame[] received = new Frame[5];
                received[ODOM] = chassis(data.optJSONObject("chassis"), requested, false);
                received[BATTERY] = battery(data.optJSONObject("battery"), requested);
                JSONObject healthJson = data.optJSONObject("health");
                HealthState parsedHealth = parseHealth(healthJson);
                boolean hasHealth = healthJson != null;
                SequenceCatalog available = SequenceCatalog.fromState(data);
                String sourceKey = new JSONArray().put(kind).put(source).put(data.optString("central_boot", "")).toString();
                for (int i = 0; i < a.length(); i++) {
                    Frame f = frame(a.getJSONObject(i), "unit", requested);
                    if (received[f.wheel] != null) throw new IOException("ユニットIDが重複しています"); received[f.wheel] = f;
                }
                ui.post(() -> {
                    if (generation != networkGeneration || isDestroyed()) return;
                    System.arraycopy(received, 0, current, 0, current.length); lastResponse = stamp;
                    batterySupported = received[BATTERY] != null;
                    healthSupported = hasHealth;
                    currentHealth = parsedHealth;
                    if (detail.equals("source_error") || detail.equals("waiting")) setCatalog("", SequenceCatalog.empty());
                    else setCatalog(sourceKey, available);
                    badge.setText(kind.equals("replay") ? "機体LAN · ログ/デモ" : "機体LAN · 実機監視");
                    String display;
                    switch (detail) {
                        case "streaming": display = "3基の状態を受信中"; break;
                        case "stale": display = "計測の期限切れ・欠測があります"; break;
                        case "waiting": display = "駆動データの受信待ち"; break;
                        case "source_error": display = kind.equals("monitor") ? "mini PC の USB 入力に異常" : "mini PC の再生ログに異常"; break;
                        default: display = detail;
                    }
                    status.setText(display); origin.setText(source); draw(SystemClock.elapsedRealtime());
                    fetching = false; nextPoll = requested + 100;
                });
            } catch (Exception e) {
                ui.post(() -> { if (generation == networkGeneration && !isDestroyed()) {
                    fetching = false; nextPoll = SystemClock.elapsedRealtime() + 1000; Arrays.fill(current, null); clearExtras();
                    badge.setText("機体LAN · 再接続待ち"); status.setText("監視サーバーに接続できません · " + reason(e)); draw(SystemClock.elapsedRealtime());
                } });
            } finally { if (c != null) c.disconnect(); }
        });
    }

    private final Runnable pulse = new Runnable() {
        @Override public void run() {
            if (!active) return;
            if (mode == LOCAL && playing) tickPlayback();
            if (mode == DEMO) tickDemo();
            if (mode == LIVE) {
                long now = SystemClock.elapsedRealtime();
                if (connected && lastResponse >= 0 && now - lastResponse >= 1500 && fetching) {
                    badge.setText("機体LAN · 応答待ち");
                    status.setText("監視サーバーから応答がありません");
                    Arrays.fill(current, null); clearExtras();
                }
                draw(now);
                if (now >= nextPoll) poll();
            }
            ui.postDelayed(this, 80);
        }
    };

    @Override protected void onResume() {
        super.onResume(); active = true;
        if (resumeMonitoring && mode == LIVE) {
            resumeMonitoring = false; connected = true; nextPoll = 0;
            badge.setText("機体LAN · 再接続中"); status.setText("監視を再開しています");
        }
        ui.removeCallbacks(pulse); ui.post(pulse);
    }

    @Override protected void onPause() {
        active = false; ui.removeCallbacks(pulse);
        if (playing) togglePlayback();
        if (mode == LIVE && connected) {
            disconnect("監視を一時停止しました"); resumeMonitoring = true; badge.setText("機体LAN · 一時停止");
        }
        super.onPause();
    }

    @Override protected void onDestroy() {
        getSystemService(ConnectivityManager.class).unregisterNetworkCallback(wifiObserver);
        networkGeneration++; fileGeneration++; network.shutdownNow(); files.shutdownNow();
        ui.removeCallbacksAndMessages(null); opponentNotes.close(); super.onDestroy();
    }
}
