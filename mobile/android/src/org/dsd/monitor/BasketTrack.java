package org.dsd.monitor;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.DashPathEffect;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.view.MotionEvent;
import android.view.View;
import android.widget.Button;

/** A horizontal court. All state changes live in OpponentNotes, never in onDraw. */
final class BasketTrack extends View {
    interface Listener {
        void placed(int front);
        void preview(String text);
    }

    private static final int[] TINT = {0xffffa398, 0xffacf6de, 0xffafd4ff};
    private static final int[] FACE = {0xff884146, 0xff165849, 0xff2e5489};
    private final int lane;
    private final float unit;
    private final Listener listener;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path outline = new Path();
    private final RectF rect = new RectF();
    private final DashPathEffect dashed;
    private final Path basket = new Path();
    private int side, front, selected=-1, pointer=-1;
    private String shift="";
    private BasketSwipe motion;
    private float cursor;

    BasketTrack(Context context, int lane, Listener listener) {
        super(context);
        this.lane=lane;
        this.listener=listener;
        unit=getResources().getDisplayMetrics().density;
        dashed=new DashPathEffect(new float[]{3*unit,3*unit},0);
        setClickable(true);
        setFocusable(true);
        paint.setTextAlign(Paint.Align.CENTER);
        paint.setTypeface(Typeface.DEFAULT_BOLD);
        paint.setStrokeCap(Paint.Cap.ROUND);
        // Local unit disk with an elliptical rim and a wire lattice.
        basket.addOval(-.66f,-.62f,.66f,-.22f,Path.Direction.CW);
        basket.moveTo(-.60f,-.38f); basket.lineTo(-.42f,.48f);
        basket.quadTo(0,.64f,.42f,.48f); basket.lineTo(.60f,-.38f);
        for(int i=-1;i<=1;i++) {
            basket.moveTo(.34f*i,-.23f); basket.lineTo(.24f*i,.49f);
        }
        basket.moveTo(-.52f,-.02f); basket.quadTo(0,.11f,.52f,-.02f);
        basket.moveTo(-.46f,.24f); basket.quadTo(0,.37f,.46f,.24f);
    }

    void setState(int front,int side,String shift) {
        reset();
        this.front=front;
        this.side=side;
        this.shift=shift==null||"定位置".equals(shift)?"":"ずれ "+shift;
        setContentDescription("T"+lane+" かご位置 "+OpponentBoard.BASKETS[front]+" "+this.shift+"　横にスワイプ、タップで選択");
        invalidate();
    }

    @Override public CharSequence getAccessibilityClassName() { return Button.class.getName(); }
    @Override public boolean performClick() { return super.performClick(); }

    private float radius() { return Math.min(34*unit, Math.min(getHeight()*.407f,getWidth()*.088f)); }
    private float at(int dock) { return (float)(getWidth()*BasketSwipe.center(dock)); }
    private void fill(int color) {
        paint.setStyle(Paint.Style.FILL);paint.setColor(color);paint.setPathEffect(null);
    }
    private void stroke(int color,float weight,boolean dash) {
        paint.setColor(color);paint.setStyle(Paint.Style.STROKE);paint.setStrokeWidth(weight);
        paint.setPathEffect(dash?dashed:null);
    }
    @Override protected void onDraw(Canvas c) {
        super.onDraw(c);
        float w=getWidth(),h=getHeight(),y=h*.5f,r=radius();
        int dock=BasketSwipe.dock(front,side);
        boolean dragging=motion!=null&&motion.dragged();
        float x=dragging?cursor:at(dock);
        float corner=8*unit;
        rect.set(0,0,w,h);outline.reset();outline.addRoundRect(rect,corner,corner,Path.Direction.CW);
        c.save(); c.clipPath(outline);
        fill(0xff122c30);c.drawRect(rect,paint);
        fill(0xff412e33);c.drawRect(0,0,.24f*w,h,paint);
        fill(0xff203f56);c.drawRect(.76f*w,0,w,h,paint);
        stroke(0x13b7eddf,unit*.55f,false);
        for(float i=18*unit;i<w;i+=18*unit)c.drawLine(i,0,i,h,paint);
        for(float j=18*unit;j<h;j+=18*unit)c.drawLine(0,j,w,j,paint);
        stroke(0x50bbdcd4,unit,false);
        c.drawLine(.24f*w,0,.24f*w,h,paint);c.drawLine(.76f*w,0,.76f*w,h,paint);
        stroke(0x4ba1d5c7,unit,true);c.drawLine(at(0),y,at(2),y,paint);
        for(int i=0;i<3;i++){
            boolean mark=i==selected;
            stroke(TINT[i],(mark?2:1)*unit,!mark);
            if(!mark)paint.setAlpha(145);
            c.drawCircle(at(i),y,(mark?1.12f:.72f)*r,paint);
            fill(TINT[i]);paint.setAlpha(170);c.drawCircle(at(i),y,.09f*r,paint);
        }
        c.restore();
        stroke(selected>=0?TINT[selected]:0x61769d9e,(selected>=0?2:1)*unit,false);
        rect.inset(unit,unit);c.drawRoundRect(rect,corner,corner,paint);
        if(!dragging&&!shift.isEmpty()){
            fill(0xffffcc62);paint.setTextSize(11*unit);c.drawText(shift,w*.33f,y+4*unit,paint);
        }
        int color=front==0?0xffbcd6d5:front==4?0xffffd980:TINT[dock];
        int face=front==0?0xff2a4248:front==4?0xff725126:FACE[dock];
        if(selected>=0)color=TINT[selected];
        fill(0x66000000);c.drawCircle(x,y+2*unit,r,paint);
        fill(face);c.drawCircle(x,y,r,paint);
        stroke(color,1.8f*unit,front==0&&!dragging);c.drawCircle(x,y,r-unit,paint);
        c.save();c.translate(x,y);c.scale(r,r);
        stroke(color,.082f,false);c.drawPath(basket,paint);
        if(!dragging){
            stroke(0xff9eb8b7,.087f,false);
            for(int sign=-1;sign<=1;sign+=2){
                if((sign<0&&dock==0)||(sign>0&&dock==2))continue;
                c.drawLine(sign*1.33f,-.18f,sign*1.50f,0,paint);
                c.drawLine(sign*1.33f,.18f,sign*1.50f,0,paint);
            }
        }
        c.restore();
        if(!dragging&&(front==0||front==4)){
            String label=front==0?"?":"途中";
            float mid=x+.77f*r, cy=y+.62f*r;
            fill(color);
            paint.setTextSize(Math.max(10*unit,.48f*r));
            float hw=paint.measureText(label)/2+4*unit;
            rect.set(mid-hw,cy-7*unit,mid+hw,cy+7*unit);
            c.drawRoundRect(rect,4*unit,4*unit,paint);
            fill(0xff13232e);c.drawText(label,mid,cy-(paint.ascent()+paint.descent())/2,paint);
        }
    }

    private void reset() {
        if(motion==null)return;
        motion=null;pointer=-1;selected=-1;
        if(getParent()!=null)getParent().requestDisallowInterceptTouchEvent(false);
        listener.preview(null);
        invalidate();
    }
    @Override public void onWindowFocusChanged(boolean focused){
        super.onWindowFocusChanged(focused);
        if(!focused)reset();
    }
    @Override protected void onDetachedFromWindow(){reset();super.onDetachedFromWindow();}
    @Override protected void onSizeChanged(int w,int h,int oldw,int oldh){
        super.onSizeChanged(w,h,oldw,oldh);reset();
    }

    @Override public boolean onTouchEvent(MotionEvent e) {
        int action=e.getActionMasked();
        if(action==MotionEvent.ACTION_DOWN){
            reset();
            int dock=BasketSwipe.dock(front,side);
            float reach=Math.max(24*unit,radius());
            if(e.getPointerCount()!=1||Math.abs(e.getX()-at(dock))>reach||
                    Math.abs(e.getY()-getHeight()/2f)>reach)return false;
            pointer=e.getPointerId(0);
            motion=new BasketSwipe(dock,getWidth()/unit,getHeight()/unit,e.getX()/unit,e.getY()/unit);
            getParent().requestDisallowInterceptTouchEvent(true);
            return true;
        }
        if(motion==null)return false;
        if(e.getPointerCount()!=1||action==MotionEvent.ACTION_CANCEL||e.getPointerId(0)!=pointer){
            reset();return true;
        }
        for(int i=0;i<e.getHistorySize();i++){
            motion.sample(e.getHistoricalX(i)/unit,e.getHistoricalY(i)/unit);
        }
        int to=motion.sample(e.getX()/unit,e.getY()/unit);
        if(motion.cancelled()){reset();return true;}
        if(action==MotionEvent.ACTION_UP){
            reset();
            if(to==BasketSwipe.TAP)performClick();
            else if(to>=0)listener.placed(BasketSwipe.front(to,side));
            return true;
        }
        if(motion.dragged()){
            selected=to;
            cursor=Math.max(at(0),Math.min(at(2),at(motion.start)+e.getX()-(float)motion.x*unit));
            listener.preview("T"+lane+"　"+(to<0?"離すと元に戻る":"離して記録　"+OpponentBoard.BASKETS[BasketSwipe.front(to,side)]));
            invalidate();
        }
        return true;
    }
}
