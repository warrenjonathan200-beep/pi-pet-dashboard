import sys
from PIL import Image
w,h=map(int,open("/sys/class/graphics/fb0/virtual_size").read().split(","))
d=open("/dev/fb0","rb").read(w*h*2); px=bytearray()
for i in range(0,len(d),2):
    v=d[i]|d[i+1]<<8; px+=bytes(((v>>11)*255//31,(v>>5&63)*255//63,(v&31)*255//31))
im=Image.frombytes("RGB",(w,h),bytes(px))
if w<h: im=im.transpose(Image.Transpose.ROTATE_90)
im.save(sys.argv[1])
