"""Generate local, seamless-in-use geological section and snow textures. Seed 210."""
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import random, math
out=Path(__file__).resolve().parents[2]/'public/site'
out.mkdir(exist_ok=True)
rng=np.random.default_rng(210)
random.seed(210)
R=random.uniform
w,h=3072,1024
def noise(n):
    return np.asarray(Image.fromarray(rng.standard_normal((max(2,h//n),w//n)).astype('f')).resize((w,h),Image.Resampling.BICUBIC))
def save(arr,name):
    im=Image.fromarray(np.uint8(np.clip(arr,0,255)))
    im.save(out/(name+'.jpg'),quality=91)
    return im
def shade(z):
    dy,dx=np.gradient(z)
    return np.clip((1+dx*.7+dy*.95)/np.sqrt(1+dx**2+dy**2),-.4,1.5)
y=np.arange(h)[:,None]+noise(130)*10+noise(27)*4+noise(4)
rock=noise(3)*1.8+noise(11)*5+noise(53)*6+noise(1)*.64
a=noise(96)*10+noise(16)*10+noise(3)*8+noise(1)*6+shade(rock)*26
soil=np.zeros((h,w,3))
for line,col in [(0,[103,70,48]),(60,[77,49,32]),(145,[55,47,44]),(370,[90,67,49]),(400,[52,44,40]),(630,[83,57,42]),(660,[54,46,42]),(805,[92,75,59]),(862,[46,42,44]),(890,[90,66,48])]:
    soil[y>=line]=col
im=Image.fromarray(np.uint8(np.clip(soil+a[:,:,None],0,255)))
draw=ImageDraw.Draw(im,'RGBA')
for i in range(39500):
    x,t=R(0,w),R(0,h)
    v=y[int(t),int(x)]
    gravel=805<v<860
    if not gravel and (v<148 or v>805 or 370<v<400 or 630<v<660):continue
    r=R(2,6) if gravel else 1+random.random()**3*9
    f=R(.23,.9)
    angle=R(-.65,.65)
    c=random.choice([(86,70,58),(133,115,101),(96,86,77),(68,59,52),(85,73,64),(59,54,46),(113,100,88),(88,79,68),(155,144,124),(53,76,89),(116,70,48)])
    pts=[]
    for j in range(7):
        u=math.pi*2*j/7
        dx,dy=r*math.cos(u)*R(.6,1.3),r*f*math.sin(u)*R(.5,1.4)
        pts.append((x+dx*math.cos(angle)-dy*math.sin(angle),t+dy*math.cos(angle)+dx*math.sin(angle)))
    draw.polygon([(p+2,q+3) for p,q in pts],(13,9,8,148))
    draw.polygon(pts,(*c,210))
    draw.polygon([*pts[3:],(x,t)],(240,229,204,49))
    draw.line(pts[4:7],(245,228,209,102),1)
    draw.polygon([*pts[:3],(x,t)],(17,12,12,80))
layer=np.asarray(im).astype(float)
muted=layer.mean(axis=2,keepdims=True)*.34+layer*.33+51
save(muted+(noise(1)*4+noise(4)*3+noise(46)*6)[:,:,None],'strata')
w=h=1536
z=noise(1)*.18+noise(8)*1.2+noise(42)*4+noise(180)*9
snow=shade(z)*24+noise(37)*6+noise(2)*4
save(snow[:,:,None]+np.array([197,207,219]),'snow')
# Fir silhouettes with independently shaded, snow-loaded boughs.
tree=Image.new('RGBA',(512,1024))
d=ImageDraw.Draw(tree)
d.polygon([(244,1024),(256,0),(268,1024)],'#463a34')
for i in range(130):
    y=940-i*7
    x=256
    r=(y/4+15)*R(.42,1)
    direction=random.choice([-1,1])
    tint=R(.55,1)
    for j in range(48):
        u=j/48
        px=x+direction*u*r
        py=y+r*(u*.6-u*u*.38)
        for k in range(5):
            l=(1-u*.75)*R(10,36)
            x2=px+R(-1,1)*l
            y2=py+R(.3,1.6)*l
            d.line((px,py-5,x2,y2),tuple(int(a*tint) for a in (36,58,66)),5)
            if k>2 and random.random()>.12:
                d.line((px,py-6,x2,y2-6),tuple(int(a*tint) for a in (171,191,212)),4)
tree.save(out/'fir.png',optimize=True)
