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
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.Window;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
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
    private final TextView[] names=new TextView[4], clocks=new TextView[4], shifts=new TextView[4];
    private final LinearLayout[] tags=new LinearLayout[4];
    private final BasketTrack[] tracks=new BasketTrack[4];
    private LinearLayout legend;
    private TextView redGoal,blueGoal;
    private boolean detailed;
    private String preview;
    private final BasketSwipe.TapGuard tapGuard=new BasketSwipe.TapGuard();
    private int nextLayer;
    private int shownAim=-1;
    private final Button[][] keys=new Button[4][PHASES.length];
    private TextView title, latest;
    private Button undo, proposal, setupKey;
    private Dialog panel;
    private AlertDialog details;
    private Button intentKey;
    private OpponentBoard state;
    private final Runnable endTileForecast=this::expireForecast;
    private void expireForecast(){
        if(state!=null&&AIM.equals(state.lastKind))tile.setText("予想終了・観察を入力");
    }
    private final Runnable tick=new Runnable() {
        @Override public void run() {
            if(panel==null)return;
            updateAdvice();
            proposal.postDelayed(this,500);
        }
    };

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
    private Dialog guardedDialog(int theme) {
        final int layer=++nextLayer;
        final float unit=activity.getResources().getDisplayMetrics().density;
        return new Dialog(activity,theme) {
            private boolean ignore;
            @Override public boolean dispatchTouchEvent(MotionEvent e) {
                int action=e.getActionMasked();
                if(action==MotionEvent.ACTION_DOWN)
                    ignore=tapGuard.blocks(layer,e.getEventTime(),e.getRawX()/unit,e.getRawY()/unit);
                if(ignore)return true;
                if(action==MotionEvent.ACTION_UP)
                    tapGuard.released(layer,e.getEventTime(),e.getRawX()/unit,e.getRawY()/unit);
                return super.dispatchTouchEvent(e);
            }
        };
    }
    private LinearLayout row(LinearLayout parent,int height) {
        return row(parent,height,0f);
    }
    private LinearLayout row(LinearLayout parent,int height,float weight) {
        LinearLayout layout=new LinearLayout(activity);
        layout.setOrientation(LinearLayout.HORIZONTAL);
        layout.setGravity(Gravity.CENTER_VERTICAL);
        parent.addView(layout,new LinearLayout.LayoutParams(-1,dp(height),weight));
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
        String desc=state.lastId<0?"観察を入力":describe(state.lastKind,state.lastSubject);
        tile.removeCallbacks(endTileForecast);
        long now=System.currentTimeMillis();
        if(AIM.equals(state.lastKind)){
            if(state.predicted(now)==0)endTileForecast.run();
            else {
                tile.setText(desc+"（予想）");
                tile.postDelayed(endTileForecast,10000-(now-state.aimedAt));
            }
        }else tile.setText(desc);
        if(panel==null) return;
        title.setText((detailed?"一覧入力":"作戦盤")+"　試合 "+match());
        legend.setVisibility(detailed?View.GONE:View.VISIBLE);
        redGoal.setText("赤陣　"+BASKETS[BasketSwipe.front(0,state.setup.side)]);
        blueGoal.setText("青陣　"+BASKETS[BasketSwipe.front(2,state.setup.side)]);
        undo.setEnabled(state.lastId>=0);
        undo.setAlpha(undo.isEnabled()?1f:.45f);
        for(int i=0;i<4;i++) {
            tracks[i].setState(state.front[i],state.setup.side,state.offset[i]);
            tracks[i].setVisibility(detailed?View.GONE:View.VISIBLE);
            if(detailed){
                clocks[i].setText(state.front[i]>0?BASKETS[state.front[i]]:
                        state.phase[i]==null?"未入力":time.format(new Date(state.at[i])));
                clocks[i].setTextColor(state.front[i]==2?COLORS[0]:state.front[i]==3?COLORS[5]:INK);
            } else {
                clocks[i].setText(state.phase[i]==null?"未入力":state.phase[i]);
                clocks[i].setTextColor(0xffa6b9c8);
            }
            String shift=state.offset[i];
            shifts[i].setText(shift==null||"定位置".equals(shift)?"":"ずれ "+shift);
            shifts[i].setVisibility(detailed&&shifts[i].length()>0?View.VISIBLE:View.GONE);
            for(int k=0;k<PHASES.length;k++) {
                boolean active=PHASES[k].equals(state.phase[i]);
                Button b=keys[i][k];
                b.setVisibility(detailed?View.VISIBLE:View.GONE);
                if(active&&!detailed)clocks[i].setTextColor(COLORS[k]);
                b.setText(PHASES[k]+(active?" ✓":""));
                b.setContentDescription(AREAS[i]+" "+PHASES[k]+(active?" 選択中":""));
                if(active!=b.isSelected()) paint(b,active?COLORS[k]:KEY,active);
            }
        }
        updateAdvice();
    }
    private void updateLast() {
        if(preview!=null){latest.setText(preview);return;}
        if(state.lastId<0) {
            latest.setText(detailed?"T番号でかご位置　·　メニューで盤面に戻る":"かごを横にスワイプ　·　T番号で相手の動き");
            return;
        }
        String tail=AIM.equals(state.lastKind)?(shownAim==0?"（予想終了）":"（予想）"):"";
        latest.setText(time.format(new Date(state.lastTime))+"　"+describe(state.lastKind,state.lastSubject)+tail);
    }
    private void updateAdvice() {
        long now=System.currentTimeMillis();
        LaneAdvisor a=new LaneAdvisor(state,now);
        Setup s=state.setup;
        int aim=state.predicted(now);
        if(aim!=shownAim) {
            shownAim=aim;
            intentKey.setText(aim==0?"相手の狙い":"狙い T"+aim);
            intentKey.setTextColor(aim==0?INK:COLORS[2]);
            for(int i=0;i<4;i++){
                GradientDrawable mark=new GradientDrawable();
                mark.setCornerRadius(dp(6));
                mark.setColor(0xff14212b);
                if(i+1==aim)mark.setStroke(dp(2),COLORS[2],dp(5),dp(3));
                else mark.setStroke(dp(1),0xff314653);
                tags[i].setBackground(mark);
                tags[i].setContentDescription("T"+(i+1)+(detailed?" かご位置":" 相手の動き")+
                        (i+1==aim?" 相手の狙い予想":""));
            }
        }
        updateLast();
        proposal.setText(a.caption());
        int color=a.mode.contains("退出優先")?COLORS[0]:a.ranked.isEmpty()?COLORS[2]:
                a.ranked.get(0).check?COLORS[4]:a.ranked.get(0).tier>0?COLORS[2]:COLORS[5];
        proposal.setTextColor(color);
        for(int i=0;i<4;i++)names[i].setTextColor(aim==i+1?COLORS[2]:!a.ranked.isEmpty()&&a.ranked.get(0).id==i+1?color:INK);
        setupKey.setText(s.name()+" "+s.rights()+" "+s.clock(a.remaining));
        if(details!=null) {
            StringBuilder msg=new StringBuilder(a.caption());
            for(String line:a.explain)if(line!=null)msg.append("\n").append(line);
            boolean late=false;
            for(LaneAdvisor.Choice c:a.ranked)if(c.label.equals("持上げ"))late=true;
            if(late)msg.append("\n\n持上げは終了時の搭載狙い。接触だけでは相手点は外れません。時間勝負は好条件での目安。実機の保持力は未確認。");
            else if(aim>0)msg.append("\n\n黄色の点線は相手の狙い。候補には残し、競合しそうな列の順位を下げます。");
            else msg.append("\n\n盤面のかごを横に動かすと位置を記録。退出から15秒で再確認。ずれは約9秒追加。");
            msg.append("\n権? は搭載権が未入力。時間はシム目安。進入可否は目視で確認。");
            details.setMessage(msg);
        }
    }
    private void chooseIntent(){
        int aim=state.predicted(System.currentTimeMillis());
        String[] items={"T1","T2","T3","T4"};
        if(aim>0)items[aim-1]+="　予想中";
        AlertDialog.Builder choices=new AlertDialog.Builder(activity)
                .setTitle("相手が狙ってる列　予想は10秒間")
                .setItems(items,(d,k)->record(AIM,AREAS[k]))
                .setNegativeButton("閉じる",null);
        if(aim>0)choices.setNeutralButton("狙いを解除",(d,w)->record(CLEAR_AIM,""));
        choices.show();
    }
    private void explain() {
        details=new AlertDialog.Builder(activity).setTitle("次のトレンチ").setMessage("")
                .setPositiveButton("自機設定",(d,k)->settings()).setNegativeButton("閉じる",null)
                .setOnDismissListener(d->details=null).create();
        updateAdvice();
        details.show();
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
        detailed=false;
        preview=null;
        Dialog d=guardedDialog(android.R.style.Theme_Material_NoActionBar);
        d.setTitle("相手機の観察");
        Window window=d.getWindow();
        window.setStatusBarColor(BG);
        window.setNavigationBarColor(BG);
        ScrollView sc=new ScrollView(activity);
        sc.setMotionEventSplittingEnabled(false);
        sc.setFillViewport(true);
        sc.setBackgroundColor(BG);
        if(android.os.Build.VERSION.SDK_INT>=35) sc.setOnApplyWindowInsetsListener((v,insets)->{
            v.setPadding(insets.getSystemWindowInsetLeft(),insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(),insets.getSystemWindowInsetBottom());
            return insets;
        });
        LinearLayout body=new LinearLayout(activity);
        body.setMotionEventSplittingEnabled(false);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(10),0,dp(10),0);
        sc.addView(body);
        LinearLayout header=row(body,42);
        title=text(header,18,"",0,3f);
        title.setAutoSizeTextTypeUniformWithConfiguration(12,19,1,TypedValue.COMPLEX_UNIT_SP);
        shownAim=-1;
        intentKey=key(header,"相手の狙い",v->chooseIntent());
        key(header,"メニュー",v->menu());
        key(header,"閉じる",v->d.dismiss());
        LinearLayout choices=row(body,44);
        proposal=key(choices,"",v->explain());
        ((LinearLayout.LayoutParams)proposal.getLayoutParams()).weight=2.8f;
        setupKey=key(choices,"自機設定",v->settings());
        legend=row(body,24);
        TextView left=text(legend,11,"相手の動き",76,0);
        left.setGravity(Gravity.CENTER);
        redGoal=text(legend,12,"",0,1f);
        TextView middle=text(legend,12,"中央",0,2.16f);
        blueGoal=text(legend,12,"",0,1f);
        redGoal.setTextColor(COLORS[0]);blueGoal.setTextColor(COLORS[4]);
        for(TextView label:new TextView[]{redGoal,middle,blueGoal}) {
            label.setGravity(Gravity.CENTER);
            label.setAutoSizeTextTypeUniformWithConfiguration(10,14,1,TypedValue.COMPLEX_UNIT_SP);
        }
        for(int j=0;j<4;j++) {
            final int i=j;
            LinearLayout lane=row(body,48,1f);
            lane.setMotionEventSplittingEnabled(false);
            LinearLayout name=new LinearLayout(activity);
            tags[i]=name;
            name.setOrientation(LinearLayout.VERTICAL);
            LinearLayout.LayoutParams labelParams=new LinearLayout.LayoutParams(dp(72),-1);
            labelParams.setMargins(0,dp(2),dp(4),dp(2));
            lane.addView(name,labelParams);
            name.setGravity(Gravity.CENTER_VERTICAL);
            name.setOnClickListener(v->{if(detailed)front(i);else phases(i);});
            names[i]=text(name,18,"T"+(i+1)+" ›",72,0);
            clocks[i]=text(name,11,"",72,0);
            shifts[i]=text(name,10,"",72,0);
            for(TextView v:new TextView[]{names[i],clocks[i],shifts[i]}){
                v.setIncludeFontPadding(false);v.setGravity(Gravity.CENTER);
            }
            shifts[i].setAutoSizeTextTypeUniformWithConfiguration(8,10,1,TypedValue.COMPLEX_UNIT_SP);
            shifts[i].setTextColor(COLORS[2]);
            tracks[i]=new BasketTrack(activity,i+1,new BasketTrack.Listener(){
                @Override public void preview(String text){
                    preview=text;
                    if(panel!=null)updateLast();
                }
                @Override public void placed(int front){
                    if(panel==d&&!detailed)record(POSITION+state.frontLabel(front),AREAS[i]);
                }
            });
            LinearLayout.LayoutParams trackParams=new LinearLayout.LayoutParams(0,-1,1f);
            trackParams.setMargins(0,dp(2),0,dp(2));
            lane.addView(tracks[i],trackParams);
            tracks[i].setOnClickListener(v->front(i));
            for(int k=0;k<PHASES.length;k++){
                final String kind=PHASES[k];
                keys[i][k]=key(lane,kind,v->record(kind,AREAS[i]));
            }
        }
        LinearLayout actions=row(body,44);
        undo=key(actions,"戻す",v->{
            if(state.lastId<0)return;
            String label=describe(state.lastKind,state.lastSubject);
            change(state.lastId,match(),true);
            Toast.makeText(activity,"取消　"+label,Toast.LENGTH_SHORT).show();
        });
        undo.setContentDescription("直前を取消");
        latest=text(actions,13,"",0,4.2f);
        latest.setGravity(Gravity.CENTER);
        latest.setAutoSizeTextTypeUniformWithConfiguration(10,16,1,TypedValue.COMPLEX_UNIT_SP);
        key(actions,"履歴",v->history()).setContentDescription("履歴・訂正");
        d.setContentView(sc);
        d.setOnDismissListener(q->{proposal.removeCallbacks(tick);panel=null;});
        panel=d;
        refresh();
        d.show();
        proposal.postDelayed(tick,500);
    }
    private void menu() {
        String[] actions={detailed?"盤面に戻る":"一覧入力","かごずれ","作業失敗","新しい試合"};
        new AlertDialog.Builder(activity).setTitle("メニュー").setItems(actions,(d,k)->{
            if(k==0){detailed=!detailed;shownAim=-1;refresh();}
            else if(k==1)offset();
            else if(k==2)new AlertDialog.Builder(activity).setTitle("相手が失敗した作業")
                    .setItems(TASKS,(q,n)->record("失敗",TASKS[n])).setNegativeButton("戻る",null).show();
            else nextMatch();
        }).setNegativeButton("閉じる",null).show();
    }
    private LinearLayout laneDialog(Dialog d,int i,String purpose) {
        d.requestWindowFeature(Window.FEATURE_NO_TITLE);
        String heading="T"+(i+1)+"　"+purpose;
        d.setTitle(heading);
        LinearLayout box=new LinearLayout(activity);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(10),dp(10),dp(10),dp(10));
        box.setBackgroundColor(BG);
        LinearLayout bar=row(box,44);
        text(bar,16,heading,0,2f);
        key(bar,"閉じる",v->d.dismiss());
        return box;
    }
    private void showLaneDialog(Dialog d,LinearLayout box) {
        d.setContentView(box);
        d.show();
        d.getWindow().setLayout(Math.min(dp(550),activity.getResources().getDisplayMetrics().widthPixels-dp(20)),-2);
    }
    private void phases(int i) {
        Dialog d=guardedDialog(android.R.style.Theme_Material_Dialog_Alert);
        LinearLayout box=laneDialog(d,i,"相手の動き");
        LinearLayout line=null;
        for(int j=0;j<PHASES.length;j++){
            if(j%4==0)line=row(box,56);
            final String phase=PHASES[j];
            boolean active=phase.equals(state.phase[i]);
            Button b=key(line,phase+(active?" ✓":""),v->{record(phase,AREAS[i]);d.dismiss();});
            if(active)paint(b,COLORS[j],true);
        }
        boolean aimed=state.predicted(System.currentTimeMillis())==i+1;
        key(line,aimed?"狙い解除":"狙ってる",v->{
            record(aimed?CLEAR_AIM:AIM,aimed?"":AREAS[i]);d.dismiss();
        }).setTextColor(COLORS[2]);
        showLaneDialog(d,box);
    }
    private void front(int i) {
        Dialog d=guardedDialog(android.R.style.Theme_Material_Dialog_Alert);
        LinearLayout box=laneDialog(d,i,"かご位置");
        LinearLayout locations=row(box,58),other=row(box,52);
        int side=state.setup.side;
        int[] order={BasketSwipe.front(0,side),1,BasketSwipe.front(2,side),4,0};
        for(int n=0;n<order.length;n++){
            int k=order[n];
            String label=(n==0?"赤陣 · ":n==2?"青陣 · ":"")+BASKETS[k];
            Button b=key(n<3?locations:other,label,v->{
                record(POSITION+state.frontLabel(k),AREAS[i]);
                d.dismiss();
            });
            if(state.front[i]==k)paint(b,COLORS[5],true);
            else if(n==0||n==2)b.setTextColor(n==0?COLORS[0]:COLORS[4]);
        }
        key(other,"かごずれ",v->{d.dismiss();offset(i);});
        TextView help=text(row(box,34),12,"両端は得点を確認したら選択。移動中は「途中」。",0,1f);
        help.setAutoSizeTextTypeUniformWithConfiguration(10,13,1,TypedValue.COMPLEX_UNIT_SP);
        showLaneDialog(d,box);
    }
    private Spinner select(LinearLayout parent,String label,String[] values,int selected) {
        LinearLayout bar=row(parent,50);
        TextView t=new TextView(activity);
        t.setText(label); t.setTextSize(16);
        bar.addView(t,new LinearLayout.LayoutParams(0,-2,1f));
        Spinner spinner=new Spinner(activity);
        ArrayAdapter<String> opts=new ArrayAdapter<>(activity,android.R.layout.simple_spinner_dropdown_item,values);
        spinner.setAdapter(opts); spinner.setSelection(selected);
        spinner.setContentDescription(label);
        bar.addView(spinner,new LinearLayout.LayoutParams(0,-1,1.45f));
        return spinner;
    }
    private void settings() {
        Setup previous=state.setup;
        ScrollView scroll=new ScrollView(activity);
        LinearLayout box=new LinearLayout(activity);
        box.setOrientation(LinearLayout.VERTICAL); box.setPadding(dp(18),0,dp(18),0); scroll.addView(box);
        Spinner side=select(box,"自陣",new String[]{"赤","青"},previous.side);
        Spinner place=select(box,"自機位置",PLACES,previous.place);
        String[] rights=new String[17]; rights[0]="未入力";
        for(int i=0;i<=15;i++)rights[i+1]=i+"回";
        Spinner credit=select(box,"残り搭載権",rights,previous.credits+1);
        int original=previous.remaining(System.currentTimeMillis());
        EditText seconds=new EditText(activity);
        seconds.setInputType(InputType.TYPE_CLASS_NUMBER);seconds.setHint("残り秒 0〜180・空欄で解除");
        if(original>=0)seconds.setText(Integer.toString(original));
        box.addView(seconds);
        CheckBox run=new CheckBox(activity);run.setText("秒数を減らす");
        run.setChecked(previous.end>0&&original>0);box.addView(run);
        Button reset=new Button(activity);reset.setText("3分にセット");
        reset.setOnClickListener(v->{seconds.setText("180");run.setChecked(true);});box.addView(reset);
        AlertDialog edit=new AlertDialog.Builder(activity).setTitle("自機設定").setView(scroll)
                .setNegativeButton("戻る",null).setPositiveButton("設定を反映",null).show();
        edit.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{
            Setup next=new Setup();
            next.side=side.getSelectedItemPosition();next.place=place.getSelectedItemPosition();
            next.credits=credit.getSelectedItemPosition()-1;
            String raw=seconds.getText().toString().trim();
            if(!raw.isEmpty()&&(!raw.matches("[0-9]{1,3}")||Integer.parseInt(raw)>180)){
                seconds.setError("0〜180秒を指定");return;
            }
            int value=raw.isEmpty()?-1:Integer.parseInt(raw);
            long now=System.currentTimeMillis();
            boolean preserve=value==original&&previous.end>0&&run.isChecked();
            next.seconds=preserve?previous.seconds:value==original?previous.remaining(now):value;
            next.end=preserve?previous.end:run.isChecked()&&next.seconds>0?now+1000L*next.seconds:0;
            if(!next.encode().equals(previous.encode()))record(SELF,next.encode());
            edit.dismiss();
        });
    }
    private void offset() {
        new AlertDialog.Builder(activity).setTitle("かごずれ · 列を選択")
                .setItems(AREAS,(d,i)->offset(i))
                .setNegativeButton("閉じる",null).show();
    }
    private void offset(int i) {
        new AlertDialog.Builder(activity).setTitle(AREAS[i]+" · 手前は自陣側、奥は相手側")
                .setItems(OFFSETS,(q,j)->record(SHIFT+OFFSETS[j],AREAS[i]))
                .setNegativeButton("戻る",null).show();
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
                labels[n]=time.format(new Date(c.getLong(1)))+"　"+describe(c.getString(2),c.getString(3))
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
        tile.removeCallbacks(endTileForecast);
        if(details!=null)details.dismiss();
        if(panel!=null)panel.dismiss();
        super.close();
    }
}
