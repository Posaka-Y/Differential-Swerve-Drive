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
    private static final int LOG = 21, CA = 22, LIVE = 1, LOCAL = 2;
    private static final int INK = 0xff142a2b, TEAL = 0xff006b60, MUTED = 0xff47615f;
    private static final String DEFAULT_HOST = "https://10.42.0.1:8765";
    private static final int FRESH_MS = 100;
    private final Handler ui = new Handler();
    private final ExecutorService network = Executors.newSingleThreadExecutor();
    private final ExecutorService files = Executors.newSingleThreadExecutor();
    private final TextView[] wheelHeaders = new TextView[3], wheelValues = new TextView[3];
    private final Dial[] dials = new Dial[3];
    private TextView badge, status, origin, clock, certificate;
    private EditText address;
    private Button play;
    private AlertDialog connectionSettings;
    private OpponentNotes opponentNotes;
    private TextView speedTile, batteryTile, sequenceTile, expandedText;
    private AlertDialog expanded, picker;
    private String expandedKey="", catalogSource="";
    private SequenceCatalog catalog=SequenceCatalog.empty();
    private int draft=-1;
    private boolean batterySupported;
    private static final int ODOM=3, BATTERY=4;
    private List<Frame> frames = Collections.emptyList();
    private final Frame[] current = new Frame[5];
    private int mode = LOCAL, index, networkGeneration, fileGeneration;
    private long position, started, duration, lastResponse = -1;
    private boolean active, playing, fetching;
    private String logName = "同梱サンプル";
    private static class Frame {
        long at, age;
        int wheel;
        boolean fresh;
        double steer, speed;
        double vx=Double.NaN, vy=Double.NaN, omega=Double.NaN, volts=Double.NaN, soc=Double.NaN;
        String boot;
        long sequence;
    }
    private class Dial extends View {
        private final Paint pen=new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path arrow=new Path();
        private double radians=Double.NaN;
        Dial() {
            super(MainActivity.this);
            setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            arrow.moveTo(0,-16);arrow.lineTo(-5,-5);arrow.lineTo(5,-5);arrow.close();
        }
        void setAngle(double value) {
            if(Double.compare(value,radians)!=0){radians=value;invalidate();}
        }
        @Override protected void onDraw(Canvas canvas){
            canvas.save();
            canvas.translate(getWidth()/2f,getHeight()/2f);
            float scale=Math.min(getWidth(),getHeight())/50f; canvas.scale(scale,scale);
            pen.setStyle(Paint.Style.FILL);pen.setColor(0xffedf3f0);canvas.drawCircle(0,0,22,pen);
            pen.setStyle(Paint.Style.STROKE);pen.setStrokeWidth(1);pen.setColor(0xff92aba5);
            canvas.drawCircle(0,0,20,pen);canvas.drawLine(0,-20,0,-17,pen);
            if(Double.isFinite(radians)){
                canvas.rotate((float)-Math.toDegrees(radians));
                pen.setColor(TEAL);pen.setStrokeWidth(3);canvas.drawLine(0,12,0,-7,pen);
                pen.setStyle(Paint.Style.FILL);canvas.drawPath(arrow,pen);
            }else{
                pen.setStyle(Paint.Style.FILL);pen.setColor(MUTED);pen.setTextAlign(Paint.Align.CENTER);
                pen.setTextSize(18);canvas.drawText("?",0,6,pen);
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
    private LinearLayout column(LinearLayout box, int color, int spacing) {
        LinearLayout p = new LinearLayout(this); p.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable bg = new GradientDrawable(); bg.setColor(color); bg.setCornerRadius(dp(12)); p.setBackground(bg);
        p.setPadding(dp(spacing), dp(spacing), dp(spacing), dp(spacing));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1,-2); lp.topMargin=dp(8); box.addView(p,lp);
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
        LinearLayout root = new LinearLayout(this); root.setOrientation(LinearLayout.VERTICAL); root.setPadding(dp(18),0,dp(18),dp(6));
        root.setFocusableInTouchMode(true); sc.addView(root); setContentView(sc);
        if (android.os.Build.VERSION.SDK_INT >= 35) {
            sc.setOnApplyWindowInsetsListener((v, insets) -> {
                v.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                        insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom()); return insets;
            });
        }
        LinearLayout head = column(root, INK, 10);
        head.setOrientation(LinearLayout.HORIZONTAL);
        head.setGravity(android.view.Gravity.CENTER_VERTICAL);
        LinearLayout title = new LinearLayout(this);
        title.setOrientation(LinearLayout.VERTICAL);
        head.addView(title, new LinearLayout.LayoutParams(0,-2,1));
        badge = label(title,"ログ再生",12,0xff89e1ca,true);
        label(title,"機体モニター",23,Color.WHITE,true);
        LinearLayout source = new LinearLayout(this);
        source.setOrientation(LinearLayout.VERTICAL);
        head.addView(source, new LinearLayout.LayoutParams(0,-2,1));
        status = label(source,"読み込み中",15,Color.WHITE,true);
        origin = label(source,"同梱サンプル",12,0xffc3d6d2,false);
        clock = label(head,"",14,0xffc3d6d2,false);

        LinearLayout wheels = new LinearLayout(this);
        root.addView(wheels,new LinearLayout.LayoutParams(-1,-2,1));
        for (int i=0;i<3;i++) {
            LinearLayout card = column(wheels,Color.WHITE,12);
            LinearLayout.LayoutParams cell = new LinearLayout.LayoutParams(0,-1,1);
            cell.topMargin = dp(8);
            if (i>0) cell.leftMargin = dp(8);
            card.setLayoutParams(cell);
            final int wheel=i;
            card.setFocusable(true);card.setOnClickListener(v -> expand("wheel"+wheel,"ユニット "+(wheel+1)));
            wheelHeaders[i] = label(card,"",14,TEAL,true);
            LinearLayout reading = new LinearLayout(this);
            reading.setGravity(android.view.Gravity.CENTER_VERTICAL);
            card.addView(reading,new LinearLayout.LayoutParams(-1,-2,1));
            dials[i] = new Dial();
            reading.addView(dials[i],new LinearLayout.LayoutParams(dp(88),dp(88)));
            LinearLayout measures = new LinearLayout(this);
            measures.setPadding(dp(6),0,0,0);
            measures.setOrientation(LinearLayout.VERTICAL);
            reading.addView(measures,new LinearLayout.LayoutParams(0,-2,1));
            wheelValues[i] = label(measures,"",21,INK,true);
        }
        LinearLayout overview = new LinearLayout(this);root.addView(overview);
        speedTile=tile(overview,"車体速度",() -> expand("speed","車体速度 · F405"));
        batteryTile=tile(overview,"バッテリー",() -> expand("battery","バッテリー"));
        sequenceTile=tile(overview,"次のシーケンス案",this::selectSequence);
        TextView opponentTile=tile(overview,"相手機の観察",() -> opponentNotes.open());
        opponentNotes=new OpponentNotes(this,opponentTile);
        LinearLayout controls = new LinearLayout(this);
        controls.setPadding(0,dp(8),0,0);
        root.addView(controls);
        play = button(controls,"再生",v -> togglePlayback());
        button(controls,"ログを開く",v -> pick(LOG));
        button(controls,"同梱サンプル",v -> load(null,"同梱サンプル"));
        button(controls,"接続設定",v -> connectionSettings.show());
        for (int i=0;i<controls.getChildCount();i++) {
            controls.getChildAt(i).setLayoutParams(new LinearLayout.LayoutParams(0,-2,1));
        }

        ScrollView settingsScroll = new ScrollView(this);
        LinearLayout settings = new LinearLayout(this);
        settings.setOrientation(LinearLayout.VERTICAL);
        settings.setPadding(dp(20),dp(8),dp(20),dp(8));
        settingsScroll.addView(settings);
        connectionSettings = new AlertDialog.Builder(this).setTitle("機体LANの接続設定")
                .setView(settingsScroll).setNegativeButton("閉じる",null).create();
        label(settings,"mini PC のアドレス",15,INK,true);
        address = new EditText(this); address.setSingleLine(true); address.setInputType(17);
        address.setText(getPreferences(0).getString("address",DEFAULT_HOST)); settings.addView(address);
        certificate=label(settings,"",13,MUTED,false); showCertificate();
        button(settings,"CA証明書を選択",v -> pick(CA));
        button(settings,"端末標準の証明書に戻す",v -> {
            getPreferences(0).edit().remove("ca").apply(); showCertificate(); disconnect("証明書設定を変更しました");
        });
        button(settings,"監視に接続",v -> connect());
        button(settings,"監視を切断",v -> disconnect("切断しました"));
        draw(0); load(null,"同梱サンプル");
    }
    private TextView tile(LinearLayout row,String name,Runnable open){
        LinearLayout box=column(row,Color.WHITE,8);
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,-2,1);
        lp.topMargin=dp(6);if(row.getChildCount()>1)lp.leftMargin=dp(8);
        box.setLayoutParams(lp);box.setFocusable(true);box.setOnClickListener(v -> open.run());
        label(box,name,12,TEAL,true);return label(box,"—",17,INK,true);
    }
    private void expand(String key,String title){
        expandedKey=key;expandedText=new TextView(this);expandedText.setPadding(dp(22),dp(8),dp(22),dp(12));
        expandedText.setTextColor(INK);expandedText.setTextSize(20);
        expanded=new AlertDialog.Builder(this).setTitle(title).setView(expandedText)
                .setPositiveButton("閉じる",null).create();
        expanded.setOnDismissListener(d -> {expanded=null;expandedText=null;expandedKey="";});
        expanded.show();draw(mode==LOCAL?position:SystemClock.elapsedRealtime());
    }
    private void setCatalog(String source,SequenceCatalog next){
        if(catalogSource.equals(source)&&catalog.sameAs(next))return;
        if(picker!=null)picker.dismiss();catalog=next;catalogSource=source;draft=-1;
    }
    private void selectSequence(){
        if(catalog.size()==0){toast("この入力には選択できるシーケンスがありません");return;}
        String[] choices=new String[catalog.size()+1];choices[0]="選択を解除";
        for(int i=0;i<catalog.size();i++)choices[i+1]=catalog.label(i)+"　"+catalog.description(i);
        picker=new AlertDialog.Builder(this).setTitle("次のシーケンス案 · 端末内の下書き")
            .setSingleChoiceItems(choices,draft+1,(d,item)->{draft=item-1;d.dismiss();draw(mode==LOCAL?position:SystemClock.elapsedRealtime());})
            .setNegativeButton("閉じる",null).create();
        picker.setOnDismissListener(d -> picker=null);picker.show();
    }
    private void pick(int code) {
        Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
        startActivityForResult(intent,code);
    }
    @Override protected void onActivityResult(int request,int result,Intent data) {
        super.onActivityResult(request,result,data);
        if(result!=RESULT_OK || data==null || data.getData()==null)return;
        Uri uri=data.getData();
        if(request==LOG)load(uri,"端末のログ");
        if(request==CA) importCertificate(uri);
    }
    private void showCertificate(){
        certificate.setText(getPreferences(0).contains("ca")?"認証 · アプリ専用CA":"認証 · 端末の信頼済みCA");
    }
    private static byte[] limited(InputStream in,int limit) throws IOException {
        ByteArrayOutputStream out=new ByteArrayOutputStream(); byte[] buf=new byte[4096]; int n;
        while((n=in.read(buf))!=-1){ if(out.size()+n>limit)throw new IOException("ファイルが大きすぎます"); out.write(buf,0,n); }
        return out.toByteArray();
    }
    private static X509Certificate parseCa(byte[] data) throws Exception {
        X509Certificate cert=(X509Certificate)CertificateFactory.getInstance("X.509")
                .generateCertificate(new ByteArrayInputStream(data)); cert.checkValidity();
        if(cert.getBasicConstraints()<0)throw new IOException("CA証明書を選んでください");
        return cert;
    }
    private void importCertificate(Uri uri) {
        files.execute(() -> {
            try(InputStream in=getContentResolver().openInputStream(uri)) {
                X509Certificate cert=parseCa(limited(in,65536));
                String encoded=Base64.encodeToString(cert.getEncoded(),Base64.NO_WRAP);
                ui.post(() -> {
                    if(isDestroyed()||isFinishing())return;
                    new AlertDialog.Builder(this).setTitle("このCAを監視接続に使いますか")
                        .setMessage(cert.getSubjectX500Principal().getName()).setNegativeButton("戻る",null)
                        .setPositiveButton("使用する",(d,w) -> {
                            getPreferences(0).edit().putString("ca",encoded).apply();
                            showCertificate(); disconnect("証明書を設定しました");
                        }).show();
                });
            } catch(Exception e){ui.post(() -> toast("証明書を開けません · "+reason(e)));}
        });
    }
    private void toast(String msg){ if(!isDestroyed())Toast.makeText(this,msg,Toast.LENGTH_LONG).show(); }
    private static String reason(Exception e){return e.getLocalizedMessage()==null?e.getClass().getSimpleName():e.getLocalizedMessage();}
    private static double number(JSONObject data,String key){
        Object x=data.opt(key);
        return x instanceof Number && Double.isFinite(((Number)x).doubleValue())?((Number)x).doubleValue():Double.NaN;
    }
    private static Frame frame(JSONObject data,String id,long at) throws Exception {
        Frame f=observation(data,at); f.wheel=data.getInt(id)-1;
        if(f.wheel<0||f.wheel>=3)throw new IOException("不明なユニット");

        f.steer=number(data,"steer_rad"); f.speed=number(data,"wheel_rad_s");
        return f;
    }
    private static Frame observation(JSONObject data,long at) {
        Frame f=new Frame(); f.at=at;
        Object raw=data.opt("age_ms");
        f.age=raw instanceof Integer || raw instanceof Long?((Number)raw).longValue():-1;
        f.fresh=Boolean.TRUE.equals(data.opt("fresh"));return f;
    }
    private static Frame chassis(JSONObject data,long at,boolean raw){
        if(data==null)return null;
        Frame f=observation(data,at);f.wheel=ODOM;
        Object bits=data.opt("sample_validity");
        long mask=!raw?56:bits instanceof Integer||bits instanceof Long?((Number)bits).longValue():0;
        if((mask&8)!=0)f.vx=number(data,"vx_mps");
        if((mask&16)!=0)f.vy=number(data,"vy_mps");
        if((mask&32)!=0)f.omega=number(data,"omega_rad_s");
        return f;
    }
    private static Frame battery(JSONObject data,long at){
        if(data==null || !Boolean.TRUE.equals(data.opt("supported")))return null;
        Frame f=observation(data,at); f.wheel=BATTERY;
        f.volts=number(data,"voltage_v");f.soc=number(data,"soc_pct");
        if(f.volts<0)f.volts=Double.NaN;
        if(f.soc<0||f.soc>100)f.soc=Double.NaN;
        return f;
    }
    private static String recordLine(BufferedReader reader) throws IOException {
        StringBuilder line=new StringBuilder();
        int c;
        while((c=reader.read())!=-1 && c!='\n'){
            if(line.length()>=8192)throw new IOException("ログの1行が長すぎます");
            line.append((char)c);
        }
        return c==-1 && line.length()==0?null:line.toString();
    }
    private static void checkMonitor(JSONObject rx) throws IOException {
        String type=rx.optString("type");
        if((rx.has("motor_en") || "drive_state".equals(type) || "central_state".equals(type) || "hello".equals(type))
                && !Integer.valueOf(0).equals(rx.opt("motor_en")))throw new IOException("出力禁止モニターのログを選んでください");
        if(rx.has("output_permitted") && !Boolean.FALSE.equals(rx.opt("output_permitted")))
            throw new IOException("出力許可を含むログです");
        if("central_state".equals(type) && (!"OUTPUT_DISABLED".equals(rx.optString("state"))
                || !Boolean.FALSE.equals(rx.opt("output_permitted")) || !Integer.valueOf(0).equals(rx.opt("selftest"))))
            throw new IOException("中央モニターの状態が不正です");
    }
    private static Frame replayFrame(JSONObject rx,long at,Frame[] previous) throws Exception {
        boolean odom="odom_state".equals(rx.optString("type"));
        if(odom && rx.getInt("unit_id")!=4)throw new IOException("不明なODOMユニット");
        Frame f=odom?chassis(rx,at,true):frame(rx,"unit_id",at);
        String boot=rx.optString("boot");
        Object seq=rx.opt("sequence");
        boolean identified=boot.matches("[0-9a-f]{16}") && !boot.equals("0000000000000000")
                && (seq instanceof Long || seq instanceof Integer) && ((Number)seq).longValue()>=0 && ((Number)seq).longValue()<=0xffffffffL;
        f.boot=identified?boot:null; f.sequence=identified?((Number)seq).longValue():-1;
        f.fresh &= identified && Integer.valueOf(1).equals(rx.opt("v")) && f.age>=0
                && !Boolean.TRUE.equals(rx.opt("expired")) && !Boolean.FALSE.equals(rx.opt("seen"));
        Frame old=previous[f.wheel];
        if(old!=null && f.boot!=null && f.boot.equals(old.boot)){
            long delta=(f.sequence-old.sequence)&0xffffffffL;
            if(delta>=0x80000000L)return null;
            if(delta==0){
                f.fresh &= old.fresh;
                if(old.age>=0)f.age=Math.max(f.age,old.age+(f.at-old.at));
                f.steer=old.steer; f.speed=old.speed;
                f.vx=old.vx;f.vy=old.vy;f.omega=old.omega;
            }
        }
        previous[f.wheel]=f; return f;
    }
    private void load(Uri uri,String name) {
        disconnectNetwork(); mode=LOCAL; playing=false; int generation=++fileGeneration;
        frames=Collections.emptyList(); Arrays.fill(current,null); index=0; duration=0; position=0; logName=name;
        badge.setText("ログ再生"); status.setText("読み込み中"); origin.setText(name); draw(0);
        files.execute(() -> {
            try(InputStream in=uri==null?getAssets().open("example.jsonl"):getContentResolver().openInputStream(uri);
                BufferedReader br=new BufferedReader(new InputStreamReader(in,StandardCharsets.UTF_8))){
                List<Frame> result=new ArrayList<>(); String line; double first=Double.NaN,last=0; long chars=0;
                Frame[] previous=new Frame[4];
                while((line=recordLine(br))!=null) {
                    chars+=line.length()+1;
                    if(chars>64L*1024*1024 || result.size()>300000)throw new IOException("ログが大きすぎます");
                    if(line.trim().isEmpty())continue;
                    JSONObject record=new JSONObject(line);
                    if(!record.has("rx"))continue;
                    double time=record.getDouble("host_s");
                    if(!Double.isFinite(time)||(!Double.isNaN(first)&&time<last))throw new IOException("ログの時刻が不正です");
                    if(Double.isNaN(first))first=time; last=time;
                    JSONObject rx=record.optJSONObject("rx");
                    if(rx==null)throw new IOException("受信データを読めません");
                    checkMonitor(rx);
                    if("drive_state".equals(rx.optString("type")) || "odom_state".equals(rx.optString("type"))){
                        Frame f=replayFrame(rx,Math.round((time-first)*1000),previous);
                        if(f!=null)result.add(f);
                    }
                }
                if(result.isEmpty())throw new IOException("駆動またはODOM状態を含むmonitor JSONLを選んでください");
                SequenceCatalog available=uri==null?SequenceCatalog.demo(getAssets().open("sequence-demo.json")):SequenceCatalog.empty();
                final long total=Math.round((last-first)*1000);
                ui.post(() -> {
                    if(generation!=fileGeneration || isDestroyed())return;
                    setCatalog("local-"+generation,available);frames=result; duration=total; status.setText("再生できます"); startPlayback();
                });
            }catch(Exception e){ui.post(() -> {if(generation==fileGeneration && !isDestroyed()){status.setText("読み込み失敗 · "+reason(e)); draw(0);}});}
        });
    }
    private void startPlayback(){
        if(!active){status.setText("一時停止");draw(position);return;}
        if(index>=frames.size() && position>=duration){Arrays.fill(current,null); index=0; position=0;}
        started=SystemClock.elapsedRealtime()-position; playing=true;
        status.setText("記録した時刻に沿って再生中"); tickPlayback();
    }
    private void togglePlayback(){
        if(mode!=LOCAL || frames.isEmpty())return;
        if(playing){position=Math.min(duration,SystemClock.elapsedRealtime()-started); playing=false; status.setText("一時停止");tickPlayback();}
        else startPlayback();
    }
    private void tickPlayback(){
        if(playing)position=Math.min(duration,SystemClock.elapsedRealtime()-started);
        while(index<frames.size()&&frames.get(index).at<=position){Frame f=frames.get(index++);current[f.wheel]=f;}
        if(playing && position>=duration){playing=false;status.setText("再生終了");}
        draw(position);
    }
    private static long age(Frame f,long now){
        return f==null||f.age<0?-1:f.age+Math.max(0,now-f.at);
    }
    private static String metric(double value,String unit){
        return Double.isFinite(value)?String.format(Locale.JAPAN,"%.2f %s",value,unit):"—";
    }
    private void overview(long now){
        Frame p=current[ODOM], battery=current[BATTERY];long ms=age(p,now);
        boolean seen=p!=null&&p.fresh&&ms>=0&&ms<FRESH_MS;
        double vx=seen?p.vx:Double.NaN,vy=seen?p.vy:Double.NaN,omega=seen?p.omega:Double.NaN;
        String speed=metric(Math.hypot(vx,vy),"m/s");
        speedTile.setText(speed);
        boolean valid=battery!=null&&battery.fresh&&age(battery,now)>=0&&age(battery,now)<1000;
        String voltage=metric(valid?battery.volts:Double.NaN,"V"), soc=metric(valid?battery.soc:Double.NaN,"%");
        String power=!batterySupported?"計測未対応":!valid?"受信待ち":Double.isFinite(battery.soc)?soc:voltage;
        batteryTile.setText(power);
        sequenceTile.setText(draft>=0?catalog.label(draft):catalog.size()>0?"候補を選ぶ":"候補未配信");
        if(expandedText==null)return;
        String body;
        if("speed".equals(expandedKey)){
            body="並進速度　"+speed+"\n前後 vx　"+metric(vx,"m/s")+"\n左右 vy　"+metric(vy,"m/s")
                    +"\n旋回 ω　"+metric(omega,"rad/s")+"\n"+(ms<0?"ODOM未受信":seen?"取得から "+ms+" ms":"ODOM期限切れ");
        }else if("battery".equals(expandedKey)){
            body=batterySupported?"電圧　"+voltage+"\n残量　"+soc+"\n"+(valid?"取得から "+age(battery,now)+" ms":"有効な電池データ待ち")
                    :"この入力はバッテリーの電圧・残量を配信していません。";
        }else{
            int unit=expandedKey.charAt(5)-'0';body=wheelHeaders[unit].getText()+"\n"+wheelValues[unit].getText();
        }
        expandedText.setText(body);
    }
    private void draw(long now){
        for(int i=0;i<3;i++){
            Frame f=current[i]; long age=f==null || f.age<0?-1:f.age+Math.max(0,now-f.at);
            boolean fresh=f!=null&&f.fresh&&age>=0&&age<FRESH_MS;
            String state=f==null||age<0?"未受信":fresh?"有効":"期限切れ";
            wheelHeaders[i].setText("UNIT 0"+(i+1)+"   "+state+(age<0?"":"  ·  "+age+" ms"));
            wheelHeaders[i].setTextColor(fresh?TEAL:MUTED);
            String steer=fresh&&Double.isFinite(f.steer)?String.format(Locale.JAPAN,"%.1f°",Math.toDegrees(f.steer)):"—";
            String speed=fresh&&Double.isFinite(f.speed)?String.format(Locale.JAPAN,"%.1f rpm",f.speed*30/Math.PI):"—";
            wheelValues[i].setText("操舵 "+steer+"\n車輪 "+speed);
            dials[i].setAngle(fresh?f.steer:Double.NaN);
        }
        overview(now);
        play.setEnabled(mode==LOCAL && !frames.isEmpty());
        play.setText(playing?"一時停止":index>=frames.size()&&position>=duration&&!frames.isEmpty()?"最初から再生":"再生");
        if(mode==LOCAL)clock.setText(String.format(Locale.JAPAN,"ログ時間   %.1f / %.1f 秒",position/1000d,duration/1000d));
        else clock.setText(lastResponse<0?"受信待ち":"最終受信から "+Math.max(0,now-lastResponse)+" ms");
    }
    private URL target;
    private boolean connected, resumeMonitoring;
    private long nextPoll;
    private void clearExtras(){batterySupported=false;setCatalog("",SequenceCatalog.empty());}
    private void disconnectNetwork(){
        networkGeneration++; connected=false; fetching=false; lastResponse=-1; clearExtras();
    }
    private void disconnect(String message){
        if(mode!=LIVE){toast(message);return;}
        disconnectNetwork(); resumeMonitoring=false; Arrays.fill(current,null);
        badge.setText("機体LAN · 切断"); status.setText(message); draw(SystemClock.elapsedRealtime());
    }
    private void connect(){
        try{
            URI base=new URI(address.getText().toString().trim());
            boolean loop="localhost".equals(base.getHost())||"127.0.0.1".equals(base.getHost());
            if(base.getHost()==null || base.getUserInfo()!=null || base.getQuery()!=null || base.getFragment()!=null ||
                    !(base.getPath().isEmpty()||"/".equals(base.getPath())) ||
                    !("https".equals(base.getScheme())||(loop&&"http".equals(base.getScheme()))))
                throw new IOException("https://ホスト:ポート を入力してください");
            target=base.resolve("/api/v1/state").toURL();
            getPreferences(0).edit().putString("address",base.toString()).apply();
            fileGeneration++; playing=false; disconnectNetwork(); mode=LIVE; connected=true; nextPoll=0;
            Arrays.fill(current,null); badge.setText("機体LAN · 接続中");
            status.setText("機体を確認しています"); origin.setText(base.toString()); connectionSettings.dismiss();
            draw(SystemClock.elapsedRealtime()); poll();
        }catch(Exception e){address.setError(reason(e));}
    }
    private SSLSocketFactory trustCa(String encoded) throws Exception {
        KeyStore keys=KeyStore.getInstance(KeyStore.getDefaultType());keys.load(null,null);
        keys.setCertificateEntry("monitor-ca",parseCa(Base64.decode(encoded,Base64.DEFAULT)));
        TrustManagerFactory tm=TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());tm.init(keys);
        SSLContext context=SSLContext.getInstance("TLS");context.init(null,tm.getTrustManagers(),null);
        return context.getSocketFactory();
    }
    private SSLSocketFactory cachedFactory;
    private String cachedCa;
    private volatile Network robotWifi;
    private final ConnectivityManager.NetworkCallback wifiObserver = new ConnectivityManager.NetworkCallback() {
        @Override public void onAvailable(Network network) {
            robotWifi = network;
        }
        @Override public void onLost(Network network) {
            if (network.equals(robotWifi)) robotWifi = null;
        }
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

    private void poll(){
        if(!connected||!active||fetching)return;
        fetching=true; int generation=networkGeneration; URL destination=target;
        String ca=getPreferences(0).getString("ca","");
        network.execute(() -> {
            HttpURLConnection c=null; long requested=SystemClock.elapsedRealtime();
            try {
                c=openMonitor(destination);c.setConnectTimeout(1800);c.setReadTimeout(1800);
                c.setUseCaches(false);c.setInstanceFollowRedirects(false);c.setRequestProperty("Accept","application/json");
                if(c instanceof HttpsURLConnection&&!ca.isEmpty()){
                    if(!ca.equals(cachedCa)){cachedFactory=trustCa(ca);cachedCa=ca;}
                    ((HttpsURLConnection)c).setSSLSocketFactory(cachedFactory);
                }
                if(c.getResponseCode()!=200)throw new IOException("HTTP "+c.getResponseCode());
                JSONObject data;
                try(InputStream in=c.getInputStream()) {
                    data=new JSONObject(new String(limited(in,65536),StandardCharsets.UTF_8));
                }
                if(data.getInt("version")!=1)throw new IOException("未対応の監視API");
                String source=data.getString("source"),kind=data.getString("mode"),detail=data.getString("status");
                if(!kind.equals("monitor")&&!kind.equals("replay"))throw new IOException("不明な動作モード");
                JSONArray a=data.getJSONArray("wheels"); if(a.length()!=3)throw new IOException("ユニット数が不正です");
                long stamp=SystemClock.elapsedRealtime(); Frame[] received=new Frame[5];
                received[ODOM]=chassis(data.optJSONObject("chassis"),requested,false);
                received[BATTERY]=battery(data.optJSONObject("battery"),requested);
                SequenceCatalog available=SequenceCatalog.fromState(data);
                String sourceKey=new JSONArray().put(kind).put(source).put(data.optString("central_boot","")).toString();
                for(int i=0;i<a.length();i++){
                    Frame f=frame(a.getJSONObject(i),"unit",requested);
                    if(received[f.wheel]!=null)throw new IOException("ユニットIDが重複しています"); received[f.wheel]=f;
                }
                ui.post(() -> {
                    if(generation!=networkGeneration || isDestroyed())return;
                    System.arraycopy(received,0,current,0,current.length); lastResponse=stamp;
                    batterySupported=received[BATTERY]!=null;
                    if(detail.equals("source_error")||detail.equals("waiting"))setCatalog("",SequenceCatalog.empty());
                    else setCatalog(sourceKey,available);
                    badge.setText(kind.equals("replay")?"機体LAN · ログ再生":"機体LAN · 実機監視");
                    String display;
                    switch(detail){
                        case "streaming": display="3基の状態を受信中"; break;
                        case "stale": display="計測の期限切れ・欠測があります"; break;
                        case "waiting": display="駆動データの受信待ち"; break;
                        case "source_error": display=kind.equals("monitor")?"機体LANは接続中 · mini PCのUSBモニター入力に異常":"機体LANは接続中 · mini PCの再生ログに異常"; break;
                        default: display=detail;
                    }
                    status.setText(display); origin.setText(source); draw(SystemClock.elapsedRealtime());
                    fetching=false; nextPoll=requested+50;
                });
            }catch(Exception e){
                ui.post(() -> {if(generation==networkGeneration && !isDestroyed()){
                    fetching=false;nextPoll=SystemClock.elapsedRealtime()+1000;Arrays.fill(current,null);clearExtras();
                    badge.setText("機体LAN · 再接続待ち"); status.setText("機体LAN・監視サーバーに接続できません · "+reason(e));draw(SystemClock.elapsedRealtime());
                }});
            }finally{if(c!=null)c.disconnect();}
        });
    }
    private final Runnable pulse=new Runnable(){
        @Override public void run(){
            if(!active)return;
            if(mode==LOCAL && playing)tickPlayback();
            if(mode==LIVE){
                long now=SystemClock.elapsedRealtime();
                if(connected && lastResponse>=0 && now-lastResponse>=1000 && fetching){
                    badge.setText("機体LAN · 応答待ち");
                    status.setText("監視サーバーから1秒以上応答がありません");
                    Arrays.fill(current,null);clearExtras();
                }
                draw(now);
                if(now>=nextPoll)poll();
            }
            ui.postDelayed(this,50);
        }
    };
    @Override protected void onResume(){
        super.onResume();active=true;
        if(resumeMonitoring && mode==LIVE){
            resumeMonitoring=false; connected=true; nextPoll=0;
            badge.setText("機体LAN · 再接続中"); status.setText("監視を再開しています");
        }
        ui.removeCallbacks(pulse);ui.post(pulse);
    }
    @Override protected void onPause(){
        active=false;ui.removeCallbacks(pulse);
        if(playing)togglePlayback();
        if(mode==LIVE && connected){
            disconnect("監視を一時停止しました"); resumeMonitoring=true; badge.setText("機体LAN · 一時停止");
        }
        super.onPause();
    }
    @Override protected void onDestroy(){
        getSystemService(ConnectivityManager.class).unregisterNetworkCallback(wifiObserver);
        networkGeneration++;fileGeneration++; network.shutdownNow();files.shutdownNow();
        ui.removeCallbacksAndMessages(null);opponentNotes.close();super.onDestroy();
    }
}
