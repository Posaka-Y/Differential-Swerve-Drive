package org.dsd.monitor;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import android.widget.TextView;
import android.widget.Toast;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/** Operator observations belong to a match on this console, independently of telemetry. */
final class OpponentNotes extends SQLiteOpenHelper {
    private static final String[] AREAS = {"第1トレンチ", "第2トレンチ", "第3トレンチ", "第4トレンチ"};
    private static final String[] TASKS = {"球回収", "球の投入", "フロント搭載", "その他・内容不明"};
    private final Activity activity;
    private final TextView tile;
    private final SimpleDateFormat time = new SimpleDateFormat("HH:mm:ss", Locale.JAPAN);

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
    private Cursor entries(boolean activeOnly) {
        return getReadableDatabase().rawQuery("SELECT id, observed_ms, kind, subject, withdrawn FROM notes "
                +"WHERE match_id=? "+(activeOnly?"AND withdrawn=0 ":"")+"ORDER BY id DESC",
                new String[]{Long.toString(match())});
    }
    private String description(Cursor c) {
        return c.getString(3)+"・"+c.getString(2);
    }
    private void refresh() {
        try(Cursor c=entries(true)) {
            tile.setText(c.moveToFirst() ? description(c) : "観察を入力");
        }
    }
    void open() {
        new AlertDialog.Builder(activity).setTitle("相手機の観察 · 試合 "+match())
                .setItems(new String[]{"エリア進入","エリア退出","作業失敗","記録・訂正","新しい試合"},
                        (d,i)->{
                            if(i==3) history();
                            else if(i==4) nextMatch();
                            else pick(i);
                        }).setNegativeButton("閉じる",null).show();
    }
    private void pick(int i) {
        String kind=new String[]{"進入","退出","失敗"}[i];
        String[] options=i==2?TASKS:AREAS;
        new AlertDialog.Builder(activity).setTitle(i==2?"相手が失敗した作業":"相手機が"+kind+"したエリア")
                .setItems(options,(d,k)->{
                    ContentValues event=new ContentValues();
                    event.put("match_id",match());
                    event.put("observed_ms",System.currentTimeMillis());
                    event.put("kind",kind);
                    event.put("subject",options[k]);
                    getWritableDatabase().insertOrThrow("notes",null,event);
                    refresh();
                }).setNegativeButton("戻る",(d,w)->open()).show();
    }
    private void history() {
        try(Cursor c=entries(false)) {
            if(c.getCount()==0){
                Toast.makeText(activity,"この試合の観察記録はありません",Toast.LENGTH_SHORT).show();
                return;
            }
            String[] labels=new String[c.getCount()];
            long[] ids=new long[c.getCount()];
            while(c.moveToNext()){
                int n=c.getPosition();
                labels[n]=time.format(new Date(c.getLong(1)))+"　"+description(c)+(c.getInt(4)==0?"":"（取消済み）");
                ids[n]=c.getInt(4)==0?c.getLong(0):-1;
            }
            new AlertDialog.Builder(activity).setTitle("観察記録 · 訂正する行を選択")
                    .setItems(labels,(d,i)->{
                        if(ids[i]<0) return;
                        new AlertDialog.Builder(activity).setTitle("この観察を取り消しますか")
                                .setMessage(labels[i]).setNegativeButton("戻る",null)
                                .setPositiveButton("記録を取消",(q,w)->{
                                    ContentValues change=new ContentValues();
                                    change.put("withdrawn",1);
                                    getWritableDatabase().update("notes",change,"id=?",new String[]{Long.toString(ids[i])});
                                    refresh();
                                }).show();
                    }).setNegativeButton("閉じる",null).show();
        }
    }
    private void nextMatch() {
        new AlertDialog.Builder(activity).setTitle("新しい試合の観察を始めますか")
                .setMessage("前の試合の観察を保存し、表示を空にします。")
                .setNegativeButton("戻る",null).setPositiveButton("新しい試合",(d,w)->{
                    getWritableDatabase().execSQL("INSERT INTO matches DEFAULT VALUES");
                    refresh();
                }).show();
    }
}
