import sys,json,time,copy; sys.path.insert(0,"/opt/pi-dashboard")
import dashboard as D, pet as P
from PIL import Image
m=json.load(open("rep2.json")); day=lambda k:time.strftime("%Y-%m-%d",time.localtime(time.time()+k*86400))
wx={"now":58,"sky":"Rain","is_day":True,"days":{day(0):(61,56,11,"0.5"),day(1):(50,29,11,"0.5")}}
sun={"ez1":421,"eco":356,"grid":1240,"ez1_kwh":2.31,"eco_kwh":1.87,"soc":62,"out":274,"exporting":False,"saved":(1.28,212.5)}
p=P.Pet("st2"); p.cal=[[480,0,0],[0,320,0]]; p.s.update(stage=3,level=12,asleep=False,gift=9e9,food=80,fun=80,energy=80,clean=80); p.say_until=0
big=copy.deepcopy(m); big["accounts"]["wild"].update(value=12345.6,profit=11345.6,today=-1234.5); sh=Image.new("RGB",(1440,640)); real=time.localtime
st=(122251,31695,25.9,"enabled"); L=real()
def r(i,*a): sh.paste(D.render(L,*a,pet=p),(i%3*480,i//3*320))
r(0,st,51,sun,wx,m,3.); p.say("I'm hungry, feed me!",99); r(1,st,51,sun,{**wx,"sky":"Partly cloudy"},big,3.); p.say_until=0
D.time.localtime=lambda *a: real(*a) if a else time.struct_time(real()[:3]+(17,)+real()[4:]); L=D.time.localtime()
r(2,st,51,sun,{**wx,"sky":"Partly cloudy","now":-10},m,3.); r(3,None,51,None,None,None,3.); p.s["stage"]=2; p.s["asleep"]=True; r(4,st,51,sun,{**wx,"is_day":False,"sky":"Clear"},{**m,"hold":None},3.); p.s.update(asleep=False,gift=1); r(5,st,51,{**sun,"exporting":True},{**wx,"sky":"Snow"},m,3.)
sh.save("scr.png"); print("screen ok")
