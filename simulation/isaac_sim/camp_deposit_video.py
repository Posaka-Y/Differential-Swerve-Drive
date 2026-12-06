"""Render the camp deposit simulation at real time using the USD visual meshes."""
import argparse
import os
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("PYOPENGL_PLATFORM", "egl")
import imageio_ffmpeg
import mujoco
import numpy as np
from OpenGL import GL as gl
from PIL import Image, ImageDraw, ImageFont
from pxr import Usd, UsdGeom, UsdPhysics

from arm_collision import visual_triangles
from camp_deposit_bench import DEFAULT_ASSET, Field, RobotBounds, run
from upper_motion import LINKS, link_paths

W, H, FPS = 1280, 720, 25
JP = "/usr/share/fonts/opentype/noto/NotoSansCJK"
PHASE = dict(LIFT="持ち上げ", ABOVE_CAMP="キャンプ上へ移動", LOWER="投下位置へ下降",
             RELEASE="静止を確認", VERIFY="解放・収納を確認", RAISE="退避上昇",
             RETRACT="アームを戻す", DONE="退避完了")


def draw_list(points, faces):
    triangles = points[faces].astype(np.float32)
    normals = np.cross(triangles[:,1]-triangles[:,0], triangles[:,2]-triangles[:,0])
    normals /= np.maximum(np.linalg.norm(normals,axis=1,keepdims=True),1e-15)
    normals = np.repeat(normals,3,axis=0)
    ident = gl.glGenLists(1)
    gl.glEnableClientState(gl.GL_VERTEX_ARRAY)
    gl.glEnableClientState(gl.GL_NORMAL_ARRAY)
    gl.glVertexPointer(3,gl.GL_FLOAT,0,triangles)
    gl.glNormalPointer(gl.GL_FLOAT,0,normals)
    gl.glNewList(ident,gl.GL_COMPILE)
    gl.glDrawArrays(gl.GL_TRIANGLES,0,len(faces)*3)
    gl.glEndList()
    gl.glDisableClientState(gl.GL_NORMAL_ARRAY)
    gl.glDisableClientState(gl.GL_VERTEX_ARRAY)
    return ident


def translated(pos, rot=None):
    m = np.eye(4)
    m[:3,3] = pos
    if rot is not None:
        m[:3,:3] = rot
    return m


def paint(ident, matrix, color):
    gl.glPushMatrix()
    gl.glMultMatrixd(matrix.T.copy())
    gl.glColor3fv(color)
    gl.glCallList(ident)
    gl.glPopMatrix()


def camera(target, direction, width, viewport):
    x,y,w,h = viewport
    gl.glViewport(x,y,w,h)
    height = width*h/w
    gl.glMatrixMode(gl.GL_PROJECTION)
    gl.glLoadIdentity()
    gl.glOrtho(-width/2,width/2,-height/2,height/2,.01,12.)
    forward = -direction/np.linalg.norm(direction)
    right = np.cross(forward,[0,0,1.])
    right /= np.linalg.norm(right)
    rot = np.array([right,np.cross(right,forward),-forward])
    m = translated(-rot@(target-4*forward),rot)
    gl.glMatrixMode(gl.GL_MODELVIEW)
    gl.glLoadMatrixd(m.T.copy())


class Scene:
    def __init__(self, field, team):
        self.team = team
        self.ctx = mujoco.GLContext(W,H)
        self.ctx.make_current()
        self.fbos = gl.glGenFramebuffers(2)
        for fbo,samples in zip(self.fbos,(4,0)):
            gl.glBindFramebuffer(gl.GL_FRAMEBUFFER,int(fbo))
            for fmt,slot in [(gl.GL_RGBA8,gl.GL_COLOR_ATTACHMENT0),(gl.GL_DEPTH_COMPONENT24,gl.GL_DEPTH_ATTACHMENT)]:
                buffer = gl.glGenRenderbuffers(1)
                gl.glBindRenderbuffer(gl.GL_RENDERBUFFER,buffer)
                gl.glRenderbufferStorageMultisample(gl.GL_RENDERBUFFER,samples,fmt,W,H)
                gl.glFramebufferRenderbuffer(gl.GL_FRAMEBUFFER,slot,gl.GL_RENDERBUFFER,buffer)
            if gl.glCheckFramebufferStatus(gl.GL_FRAMEBUFFER)!=gl.GL_FRAMEBUFFER_COMPLETE:
                raise RuntimeError("Incomplete render target")
        gl.glEnable(gl.GL_DEPTH_TEST)
        gl.glEnable(gl.GL_COLOR_MATERIAL)
        gl.glEnable(gl.GL_LIGHTING)
        gl.glEnable(gl.GL_LIGHT0)
        gl.glLightfv(gl.GL_LIGHT0,gl.GL_DIFFUSE,[.82,.85,.9,1])
        gl.glLightModelfv(gl.GL_LIGHT_MODEL_AMBIENT,[.46,.46,.46,1])
        gl.glLightModeli(gl.GL_LIGHT_MODEL_TWO_SIDE,gl.GL_TRUE)
        self.camp = field.camps[team+"Camp"]
        stage = Usd.Stage.Open(str(DEFAULT_ASSET))
        cache = UsdGeom.XformCache()
        paths = link_paths(stage.GetDefaultPrim().GetPath())
        inv = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(paths["base_link"])).GetInverse()
        self.robot = []
        for prim in stage.Traverse():
            if not prim.HasAPI(UsdPhysics.RigidBodyAPI):
                continue
            try:
                shape = draw_list(*visual_triangles(prim,cache))
            except ValueError as err:
                if "No visual mesh" not in str(err):
                    raise
                continue
            key = next((k for k in LINKS if paths[k] == prim.GetPath()),None)
            fixed = np.asarray(cache.GetLocalToWorldTransform(prim)*inv).T
            color = (.50,.58,.63)
            if "wheel" in prim.GetName().lower(): color = (.19,.22,.25)
            if key in LINKS[1:]: color = (.45,.66,.76) if key != LINKS[-1] else (.86,.69,.37)
            self.robot.append((shape,key,fixed,color))
        fs = field.stage
        self.background = []
        for group,color in [("Floor",(.18,.33,.31)),("Timber",(.65,.50,.33)),("Tape",(.84,.85,.77))]:
            prim = fs.GetPrimAtPath("/Field/"+group)
            self.background.append((draw_list(*visual_triangles(prim,cache)),np.eye(4),color))
        self.basket = draw_list(*visual_triangles(fs.GetPrimAtPath(f"/Field/Baskets/{team}Camp/Visual"),cache))
        supply = fs.GetPrimAtPath(f"/Field/Supplies/{team}10")
        self.ball = draw_list(*visual_triangles(supply,cache))
        self.supplies = field.supplies

    def image(self, physics, seq, q, dock, motion):
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER,int(self.fbos[0]))
        gl.glClearColor(.075,.11,.13,1)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT)
        along = self.camp-dock.xyz
        along[2] = 0
        along /= np.linalg.norm(along)
        side = np.array([along[1],-along[0],0])
        main_target = (dock.xyz+self.camp)/2 - .06*along
        main_target[2] = .32
        close_target = self.camp + [0,0,.23]
        views = [(main_target,side+.34*along+[0,0,.57],1.66,(0,76,822,550)),
                 (close_target,side+.55*along+[0,0,2.5],.48,(828,76,452,550))]
        frames = motion.body.world(q)
        base = translated(dock.xyz,dock.rotation)
        camp = physics.data.body("camp")
        for target,direction,width,viewport in views:
            camera(target,direction,width,viewport)
            gl.glLightfv(gl.GL_LIGHT0,gl.GL_POSITION,[.4,-.8,1.8,0])
            for obj in self.background:
                paint(*obj)
            for shape,key,matrix,color in self.robot:
                paint(shape,base@(frames[key] if key else matrix),color)
            paint(self.basket,translated(camp.xpos,camp.xmat.reshape(3,3)),(.75,.79,.79))
            for name,pos in self.supplies.items():
                if name in self.ball_ids:
                    pos = physics.data.body(name).xpos
                paint(self.ball,translated(pos),(.95,.17,.11) if name.startswith("Red") else (.12,.48,.97))
        gl.glBindFramebuffer(gl.GL_READ_FRAMEBUFFER,int(self.fbos[0]))
        gl.glBindFramebuffer(gl.GL_DRAW_FRAMEBUFFER,int(self.fbos[1]))
        gl.glBlitFramebuffer(0,0,W,H,0,0,W,H,gl.GL_COLOR_BUFFER_BIT,gl.GL_NEAREST)
        gl.glBindFramebuffer(gl.GL_READ_FRAMEBUFFER,int(self.fbos[1]))
        raw = gl.glReadPixels(0,0,W,H,gl.GL_RGB,gl.GL_UNSIGNED_BYTE)
        return Image.frombytes("RGB",(W,H),raw).transpose(Image.Transpose.FLIP_TOP_BOTTOM)


class Video:
    def __init__(self, field, team, output):
        self.scene = Scene(field,team)
        self.scene.ball_ids = {f"{team}{i}" for i in range(10,14)}
        self.frame = 0
        self.font = {n:ImageFont.truetype(JP+"-Medium.ttc",n,index=0) for n in (16,19,22,32)}
        self.writer = imageio_ffmpeg.write_frames(str(output),(W,H),fps=FPS,codec="libx264",
            macro_block_size=1,output_params=["-crf","19","-preset","veryfast","-movflags","+faststart"])
        self.writer.send(None)

    def __call__(self, physics, seq, q, dock, motion):
        finished = seq.phase.name == "DONE" and len(seq.stored) == 4
        if not finished and physics.data.time+1e-8 < self.frame/FPS:
            return
        img = self.scene.image(physics,seq,q,dock,motion)
        d = ImageDraw.Draw(img)
        ink = "#eef4f4"
        d.rectangle((0,0,W,93),fill="#14242c")
        d.rectangle((0,644,W,H),fill="#14242c")
        d.text((29,12),"自陣キャンプへのサプライ投入",font=self.font[32],fill=ink)
        d.text((31,59),f"{'赤' if seq.team=='Red' else '青'}側   /   Vortex Catcher に保持した球から開始",font=self.font[19],fill="#b6cdd0")
        d.text((852,24),"収納",font=self.font[22],fill="#b6cdd0")
        d.text((916,15),f"{len(seq.stored)} / 4",font=self.font[32],fill=ink)
        d.text((1090,24),f"{physics.data.time:05.2f}  s",font=self.font[22],fill=ink)
        for x,label in [(14,"機体とアーム"),(842,"キャンプ開口")]:
            d.rounded_rectangle((x,106,x+128,140),5,fill="#20363c")
            d.text((x+12,109),label,font=self.font[19],fill=ink)
        d.ellipse((31,671,48,688),fill="#ff6657" if seq.team=="Red" else "#448dff")
        d.text((65,658),seq.ball,font=self.font[32],fill=ink)
        d.text((220,662),PHASE[seq.phase.name],font=self.font[22],fill=ink)
        d.text((960,666),"シミュレーション  /  等速",font=self.font[19],fill="#b6cdd0")
        pixels = img.tobytes()
        for _ in range(FPS if finished else 1):
            self.writer.send(pixels)
            self.frame += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library",type=Path,required=True)
    parser.add_argument("--team",choices=["Red","Blue"],default="Red")
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    field = Field()
    video = Video(field,args.team,args.output.with_suffix(".partial.mp4"))
    try:
        result = run(args.team,4,args.library,field,RobotBounds(),video)
        assert result["stored"]==4
    finally:
        video.writer.close()
        video.scene.ctx.free()
    args.output.with_suffix(".partial.mp4").replace(args.output)
    print(result["stored"],video.frame,result["balls"][-1],flush=True)


if __name__=="__main__":
    main()
