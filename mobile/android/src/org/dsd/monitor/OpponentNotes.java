package org.dsd.monitor;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Dialog;
import android.content.ContentValues;
import android.content.res.ColorStateList;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

import static org.dsd.monitor.OpponentBoard.*;

/** Operator-only match notes. No telemetry writes, motion requests or network access. */
final class OpponentNotes extends SQLiteOpenHelper {
    private static final int BG=0xff0c151c, KEY=0xff192630, INK=0xfff2f6fa, LINE=0xff84929f;
    private static final int[] COLORS={0xffff897b,0xffff897b,0xffffcc59,0xffffcc59,0xff94c9ff,0xff62e7c5,0xffabb7c7};
    private final Activity activity;
    private final TextView tile;
    private final SimpleDateFormat time=new SimpleDateFormat("HH:mm:ss",Locale.JAPAN);
    private final TextView[] clocks=new TextView[4], shifts=new TextView[4];
    private final Button[][] keys=new Button[4][PHASES.length];
    private TextView title, latest;
    private Button undo;
    private Dialog panel;
    private OpponentBoard state;

    OpponentNotes(Activity activity, TextView tile) {
        super(activity,"opponent-observations.db",null,1);
        this.activity=activity;
        this.tile=tile;
        refresh();
    }

    @Override public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE matches (id INTEGER PRIMARY KEY)");
        db.execSQL("INSERT INTO matches DEFAULT VALUES");
        db.execSQL("CREATE TABLE notes (id INTEGER PRIMARY KEY, match_id INTEGER NOT NULL, observed_ms INTEGER NOT NULL,"
                +" kind TEXT NOT NULL, subject TEXT NOT NULL, withdrawn INTEGER NOT NULL DEFAULT 0)");
    }
    @Override public void onUpgrade(SQLiteDatabase db,int from,int to) {
        throw new IllegalStateException("Unsupported observation schema");
    }
    private long match() {
        try(Cursor c=getReadableDatabase().rawQuery("SELECT max(id) FROM matches",null)) {
            c.moveToFirst();
            return c.getLong(0);
        }
    }
    private Cursor entries() {
        return getReadableDatabase().rawQuery("SELECT id, observed_ms, kind, subject, withdrawn FROM notes "
                +"WHERE match_id=? ORDER BY id DESC",new String[]{Long.toString(match())});
    }
    private int dp(int n) {
        return Math.round(n*activity.getResources().getDisplayMetrics().density);
    }
    private LinearLayout row(LinearLayout parent,int height) {
        LinearLayout layout=new LinearLayout(activity);
        layout.setOrientation(LinearLayout.HORIZONTAL);
        layout.setGravity(Gravity.CENTER_VERTICAL);
        parent.addView(layout,new LinearLayout.LayoutParams(-1,dp(height),height==56?1f:0f));
        return layout;
    }
    private TextView text(LinearLayout box,int size,String content,int width,float weight) {
        TextView v=new TextView(activity);
        v.setTextColor(INK);
        v.setTextSize(size);
        v.setTypeface(Typeface.DEFAULT_BOLD);
        v.setSingleLine();
        v.setText(content);
        box.addView(v,new LinearLayout.LayoutParams(dp(width),-2,weight));
        return v;
    }
    private void paint(Button b,int color,boolean active) {
        GradientDrawable bg=new GradientDrawable();
        bg.setCornerRadius(dp(8));
        bg.setColor(color);
        if(!active) bg.setStroke(dp(1),LINE);
        b.setBackground(new RippleDrawable(ColorStateList.valueOf(0x55ffffff),bg,null));
        b.setTextColor(active?BG:INK);
        b.setSelected(active);
    }
    private Button key(LinearLayout parent,String label,View.OnClickListener action) {
        Button b=new Button(activity);
        b.setText(label);
        b.setAllCaps(false);
        b.setSingleLine();
        b.setMinimumWidth(0); b.setMinWidth(0);
        b.setMinHeight(0); b.setMinimumHeight(0);
        b.setPadding(dp(2),0,dp(2),0);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setAutoSizeTextTypeUniformWithConfiguration(10,18,1,TypedValue.COMPLEX_UNIT_SP);
        b.setOnClickListener(action);
        paint(b,KEY,false);
        LinearLayout.LayoutParams params=new LinearLayout.LayoutParams(0,-1,1f);
        params.setMargins(dp(3),dp(3),dp(3),dp(3));
        parent.addView(b,params);
        return b;
    }
    private void refresh() {
        state=new OpponentBoard();
        try(Cursor c=entries()) {
            while(c.moveToNext()) state.accept(c.getLong(0),c.getLong(1),c.getString(2),c.getString(3),c.getInt(4)!=0);
        }
        String desc=state.lastId<0?"観察を入力":state.lastSubject+"・"+state.lastKind;
        tile.setText(desc);
        if(panel==null) return;
        title.setText("相手機の観察　試合 "+match());
        latest.setText(state.lastId<0?desc:time.format(new Date(state.lastTime))+"　"+desc);
        undo.setEnabled(state.lastId>=0);
        undo.setAlpha(undo.isEnabled()?1f:.45f);
        for(int i=0;i<4;i++) {
            clocks[i].setText(state.phase[i]==null?"未入力":time.format(new Date(state.at[i])));
            String shift=state.offset[i];
            shifts[i].setText(shift==null||"定位置".equals(shift)?"":"ずれ "+shift);
            shifts[i].setVisibility(shifts[i].length()>0?View.VISIBLE:View.GONE);
            for(int k=0;k<PHASES.length;k++) {
                boolean active=PHASES[k].equals(state.phase[i]);
                Button b=keys[i][k];
                b.setText(PHASES[k]+(active?" ✓":""));
                b.setContentDescription(AREAS[i]+" "+PHASES[k]+(active?" 選択中":""));
                if(active!=b.isSelected()) paint(b,active?COLORS[k]:KEY,active);
            }
        }
    }
    private void record(String kind,String subject) {
        long now=System.currentTimeMillis();
        if(state.repeated(now,kind,subject)) return;
        ContentValues e=new ContentValues();
        e.put("match_id",match());
        e.put("observed_ms",now);
        e.put("kind",kind);
        e.put("subject",subject);
        getWritableDatabase().insertOrThrow("notes",null,e);
        refresh();
    }
    private void change(long id,long matchId,boolean withdraw) {
        ContentValues change=new ContentValues();
        change.put("withdrawn",withdraw?1:0);
        getWritableDatabase().update("notes",change,"id=? AND match_id=?",
                new String[]{Long.toString(id),Long.toString(matchId)});
        refresh();
    }
    void open() {
        if(panel!=null) return;
        Dialog d=new Dialog(activity,android.R.style.Theme_Material_NoActionBar);
        d.setTitle("相手機の観察");
        Window window=d.getWindow();
        window.setStatusBarColor(BG);
        window.setNavigationBarColor(BG);
        ScrollView sc=new ScrollView(activity);
        sc.setFillViewport(true);
        sc.setBackgroundColor(BG);
        if(android.os.Build.VERSION.SDK_INT>=35) sc.setOnApplyWindowInsetsListener((v,insets)->{
            v.setPadding(insets.getSystemWindowInsetLeft(),insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(),insets.getSystemWindowInsetBottom());
            return insets;
        });
        LinearLayout body=new LinearLayout(activity);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(10),0,dp(10),0);
        sc.addView(body);
        LinearLayout header=row(body,50);
        title=text(header,18,"",0,3f);
        title.setAutoSizeTextTypeUniformWithConfiguration(12,19,1,TypedValue.COMPLEX_UNIT_SP);
        key(header,"新しい試合",v->nextMatch());
        key(header,"閉じる",v->d.dismiss());
        for(int j=0;j<4;j++) {
            final int i=j;
            LinearLayout lane=row(body,56);
            LinearLayout name=new LinearLayout(activity);
            name.setOrientation(LinearLayout.VERTICAL);
            lane.addView(name,new LinearLayout.LayoutParams(dp(72),-2));
            text(name,18,"T"+(i+1),72,0);
            clocks[i]=text(name,11,"",72,0);
            shifts[i]=text(name,10,"",72,0);
            shifts[i].setTextColor(COLORS[2]);
            for(int k=0;k<PHASES.length;k++){
                final String kind=PHASES[k];
                keys[i][k]=key(lane,kind,v->record(kind,AREAS[i]));
            }
        }
        LinearLayout actions=row(body,52);
        undo=key(actions,"直前を取消",v->{
            if(state.lastId<0)return;
            String label=state.lastSubject+"・"+state.lastKind;
            change(state.lastId,match(),true);
            Toast.makeText(activity,"取消　"+label,Toast.LENGTH_SHORT).show();
        });
        key(actions,"履歴・訂正",v->history());
        key(actions,"かごずれ",v->offset());
        key(actions,"作業失敗",v->new AlertDialog.Builder(activity).setTitle("相手が失敗した作業")
                .setItems(TASKS,(q,k)->record("失敗",TASKS[k])).setNegativeButton("戻る",null).show());
        LinearLayout footer=row(body,26);
        latest=text(footer,13,"",0,2f);
        latest.setAutoSizeTextTypeUniformWithConfiguration(10,14,1,TypedValue.COMPLEX_UNIT_SP);
        text(footer,11,"端末内の手入力・機体操作なし",174,0).setGravity(Gravity.END);
        d.setContentView(sc);
        d.setOnDismissListener(q->panel=null);
        panel=d;
        refresh();
        d.show();
    }
    private void offset() {
        new AlertDialog.Builder(activity).setTitle("かごずれ · 列を選択")
                .setItems(AREAS,(d,i)->new AlertDialog.Builder(activity)
                    .setTitle(AREAS[i]+" · 手前は自陣側、奥は相手側")
                    .setItems(OFFSETS,(q,j)->record(SHIFT+OFFSETS[j],AREAS[i]))
                    .setNegativeButton("戻る",null).show())
                .setNegativeButton("閉じる",null).show();
    }
    private void history() {
        long matchId=match();
        try(Cursor c=entries()) {
            if(c.getCount()==0){
                Toast.makeText(activity,"この試合の観察記録はありません",Toast.LENGTH_SHORT).show();
                return;
            }
            String[] labels=new String[c.getCount()];
            long[] ids=new long[c.getCount()];
            boolean[] active=new boolean[c.getCount()];
            while(c.moveToNext()){
                int n=c.getPosition();
                active[n]=c.getInt(4)==0;
                labels[n]=time.format(new Date(c.getLong(1)))+"　"+c.getString(3)+"・"+c.getString(2)
                        +(active[n]?"":"（取消済み）");
                ids[n]=c.getLong(0);
            }
            new AlertDialog.Builder(activity).setTitle("履歴・訂正 · 試合 "+matchId)
                    .setItems(labels,(d,i)->new AlertDialog.Builder(activity)
                        .setTitle(active[i]?"この観察を取り消しますか":"この観察を復元しますか")
                        .setMessage(labels[i]).setNegativeButton("戻る",null)
                        .setPositiveButton(active[i]?"取消":"復元",(q,w)->change(ids[i],matchId,active[i])).show())
                    .setNegativeButton("閉じる",null).show();
        }
    }
    private void nextMatch() {
        new AlertDialog.Builder(activity).setTitle("新しい試合の観察を始めますか")
                .setMessage("前の試合の観察を保存し、4列を未入力に戻します。")
                .setNegativeButton("戻る",null).setPositiveButton("新しい試合",(d,w)->{
                    getWritableDatabase().execSQL("INSERT INTO matches DEFAULT VALUES");
                    refresh();
                }).show();
    }
    @Override public synchronized void close(){
        if(panel!=null)panel.dismiss();
        super.close();
    }
}
