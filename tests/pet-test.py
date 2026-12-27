import sys,time,os,glob; sys.path.insert(0,"/opt/pi-dashboard")
for f in glob.glob("st2/*"): os.remove(f)
os.makedirs("st2",exist_ok=True)
import pet as P, evolve
import datetime
mono=[5000.0]; P.time.monotonic=lambda:mono[0]
wall=[datetime.datetime(2026,12,23,12).timestamp()]
def go(sec,step=60,sun=0,p=None):
    n=int(sec/step)
    for _ in range(n): mono[0]+=step; wall[0]+=step; p.tick(sun,None)
def new(**k):
    p=P.Pet("st2",None,lambda:wall[0]); p.cal=[[480,0,0],[0,320,0]]
    p.s.update(stage=1,level=1,food=60,fun=60,energy=80,clean=60,day=0,done=[],gift=0,asleep=False,last=wall[0],**{}); p.s.update(k); return p
today=datetime.date.fromtimestamp(wall[0]).toordinal()
# old save without the new fields loads
P.save_json("st2/pet.json",{"food":78,"fun":100,"energy":70,"clean":88,"xp":49.8,"level":7,"stage":1,"cracks":5,"asleep":False,"born":1,"last":wall[0],"best":8})
p=P.Pet("st2",None,lambda:wall[0]); p.cal=[[480,0,0],[0,320,0]]; assert p.s["streak"]==0 and p.ready()
# never evolves unattended, whatever the level
p.gain(5000); lv=p.s["level"]; assert lv>12 and p.s["stage"]==1; go(86400,p=p); assert p.s["stage"]==1 and not p.scene
# tap (even asleep) starts it; taps ignored during; ends by itself; one stage at a time
p.s["asleep"]=True; p.tap(120,120); assert p.scene and not p.s["asleep"]
for i in range(200):
    if not p.scene: break
    assert p.draw(mono[0]).size==(240,320)
    if p.scene and mono[0]-p.scene<12: p.tap(30,280); assert p.scene
    mono[0]+=.1
assert p.s["stage"]==2 and not p.scene and P.load_json("st2/pet.json")["stage"]==2 and p.ready()
p.tap(120,120); assert p.scene; mono[0]+=14; p.tap(120,120); assert p.s["stage"]==3 and not p.ready()
# power cut mid-scene: still waiting afterwards
p=new(level=5); p.save(); p.tap(120,120); assert p.scene; q=P.Pet("st2",None,lambda:wall[0]); assert q.s["stage"]==1 and q.ready()
# buttons still work while it waits
p=new(level=5); p.tap(30,280); assert p.s["food"]==85 and not p.scene
# daily hello + streak
p=new(level=30); x=p.s["xp"]=0; p.tap(120,120) if not p.ready() else p.hello(); assert p.s["xp"]>=20 and p.s["streak"]==1
a=p.s["xp"]; p.hello(); assert p.s["xp"]==a
wall[0]+=86400; p.hello(); assert p.s["streak"]==2 and p.s["xp"]==a+25
wall[0]+=3*86400; p.hello(); assert p.s["streak"]==1
wall[0]-=5*86400; a=p.s["xp"]; p.hello(); assert p.s["xp"]==a; wall[0]+=5*86400
# all three today
p=new(stage=3,level=30); p.hello(); p.s["xp"]=0; p.act("Feed"); p.act("Clean"); assert p.s["xp"]==6; p.act("Play"); mono[0]+=14; p.draw(mono[0]); assert p.s["xp"]==6+10+25,p.s["xp"]
p.s.update(food=20); p.act("Feed"); assert p.s["xp"]==44
# gift appears, waits, opens once
p=new(stage=3,level=30); p.hello(); go(3.2*3600,p=p); 
assert p.gift_here(); p.draw(mono[0]); x=p.s["xp"]; p.tap(200,150); assert p.s["xp"]==x+15 and not p.gift_here(); p.petted=mono[0]; p.tap(200,150); assert p.s["xp"]==x+15
# solar, happy hours, sleep
p=new(stage=3,level=30,food=100,fun=100,clean=100,energy=100,gift=9e9); p.s["xp"]=0; go(3600,sun=500,p=p); assert abs(p.s["xp"]-8)<.3,p.s["xp"]
wall[0]=datetime.datetime(2027,2,1,12).timestamp()
p=new(stage=3,level=30,asleep=True,gift=9e9,slept=0); p.touched=-9999; p.s["xp"]=0; go(1.6*3600,p=p); assert not p.s["asleep"] and p.s["xp"]<10,p.s   # nap: no bonus
wall[0]=datetime.datetime(2027,2,1,23).timestamp()
p=new(stage=3,level=30,asleep=True,gift=9e9,slept=0); p.touched=-9999; p.s["xp"]=0; go(7*3600,p=p); assert p.s["asleep"]; go(1.2*3600,p=p); assert not p.s["asleep"] and p.s["xp"]>=10,p.s
# fetch for all, long absence
for st in (1,2,3):
    p=new(stage=st,level=4); p.act("Play")
    while p.game: p.draw(mono[0]); mono[0]+=.1
p.tick(0,None); wall[0]+=40*86400; p.tick(800,None); assert p.s["stage"]==3
print("rules ok")
