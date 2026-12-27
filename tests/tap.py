import json,os,struct,sys,time,glob
c=json.load(open(os.path.realpath("/var/lib/pi-dashboard")+"/touch.json")); X,Y=map(float,sys.argv[1:3])
(a,b,e),(f,g,h)=c; D=a*g-b*f; rx=((X-e)*g-b*(Y-h))/D*4096; ry=(a*(Y-h)-f*(X-e))/D*4096
dev=next("/dev/input/"+os.path.basename(p) for p in glob.glob("/sys/class/input/event*") if "ADS7846" in open(p+"/device/name").read())
fd=os.open(dev,os.O_WRONLY); ev=lambda t,k,v:os.write(fd,struct.pack("llHHi",0,0,t,k,int(v)))
for i in range(9):
    ev(3,0,rx+i%2); ev(3,1,ry+i%2); ev(3,24,200+i%2)
    if i==0: ev(1,330,1)
    ev(0,0,0); time.sleep(.02)
ev(3,24,0); ev(1,330,0); ev(0,0,0)
