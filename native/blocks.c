// Small deterministic BC3 writer. Palette endpoints are fitted in RGB space.
// Alpha is encoded independently so packed normal X never pollutes other fields.
#include "shared.h"
typedef struct {B r,g,b,a;} RGBA;
static const RGBA*image;
static B*blocks;
static int w,h;
static inline U rgb565(V c){
 return (((U)(sat(c.x/255)*31+.5f))<<11)|(((U)(sat(c.y/255)*63+.5f))<<5)|((U)(sat(c.z/255)*31+.5f));
}
static inline V expand(U p){
 U r=p>>11,g=(p>>5)&63,b=p&31;
 return v((r<<3)|(r>>2),(g<<2)|(g>>4),(b<<3)|(b>>2));
}
static float nearest(V p[16],U a,U b,U*indices){
 V c=expand(a),d=expand(b),table[4]={c,d,blend(c,d,1.f/3),blend(c,d,2.f/3)};
 float err=0;*indices=0;
 FOR(j,16){
  int best=0;float min=1e18f;
  FOR(k,4){
   V e=sub(p[j],table[k]);float dist=dot(e,e);
   if(dist<min){min=dist;best=k;}
  }
  *indices|=(U)best<<(2*j);err+=min;
 }
 return err;
}
static void encode_rgb(B*dst,V p[16]){
 V mean={0},lo=v(255,255,255),hi=v(0,0,0);
 FOR(i,16){mean=add(mean,p[i]);lo=min3(lo,p[i]);hi=max3(hi,p[i]);}
 mean=mul(mean,.0625f);
 V row0={0},row1={0},row2={0};
 FOR(i,16){
  V d=sub(p[i],mean);row0=mad(row0,d,d.x);row1=mad(row1,d,d.y);row2=mad(row2,d,d.z);
 }
 V dir=row0.x>=row1.y?(row0.x>=row2.z?row0:row2):(row1.y>=row2.z?row1:row2);
 FOR(i,3)dir=unit(v(dot(dir,row0),dot(dir,row1),dot(dir,row2)));
 float low=1.e20f,high=-1.e20f;
 FOR(i,16){float d=dot(dir,sub(p[i],mean));low=fminf(low,d);high=fmaxf(high,d);}
 V first=mad(mean,dir,high),second=mad(mean,dir,low);
 U bestA=0,bestB=0,chosen=0;float minimum=1.e20f;
 FOR(pass,4){
  // For flat surfaces, fit the mean using intermediate palette steps, too.
  if(pass==3){first=hi;second=lo;}
  U a=rgb565(first),b=rgb565(second),index;
  if(a<b){U t=a;a=b;b=t;}
  if(a==b){if(a==65535)b--;else a++;}
  float err=nearest(p,a,b,&index);
  if(err<minimum){bestA=a;bestB=b;chosen=index;minimum=err;}
  if(err<.001f)break;
  float xx=0,xy=0,yy=0;
  V left={0},right={0};const float factors[4]={1,0,2.f/3,1.f/3};
  FOR(i,16){
   float x=factors[(index>>(2*i))&3],y=1-x;
   xx+=x*x;xy+=x*y;yy+=y*y;left=mad(left,p[i],x);right=mad(right,p[i],y);
  }
  float det=xx*yy-xy*xy;
  if(det<.001f){
   V d=v(5.1f,2.7f,5.1f);
   first=add(mean,d);second=sub(mean,d);
  }else{
   first=mul(sub(mul(left,yy),mul(right,xy)),1/det);
   second=mul(sub(mul(right,xx),mul(left,xy)),1/det);
  }
 }
 dst[0]=bestA&255;dst[1]=bestA>>8;dst[2]=bestB&255;dst[3]=bestB>>8;
 FOR(i,4)dst[4+i]=(B)(chosen>>(8*i));
}
static void tile(int low,int high){
 int span=(w+3)/4;
 EACH(i,low,high){
  int x=i%span*4,y=i/span*4;
  V p[16];int a[16];int amin=255,amax=0;
  FOR(j,16){
   int u=x+(j&3),t=y+(j>>2);if(u>=w)u=w-1;if(t>=h)t=h-1;
   RGBA sample=image[u+w*t];p[j]=v(sample.r,sample.g,sample.b);a[j]=sample.a;
   if(amin>a[j])amin=a[j];
   if(amax<a[j])amax=a[j];
  }
  B*dst=blocks+i*16;
  dst[0]=amax;dst[1]=amin;uint64_t mask=0;
  if(amax!=amin)FOR(j,16){
   int slot=((amax-a[j])*7+(amax-amin)/2)/(amax-amin);
   int num=slot==7?1:slot==0?0:slot+1;
   mask|=(uint64_t)num<<(3*j);
  }
  FOR(j,6)dst[2+j]=(B)(mask>>(8*j));
  encode_rgb(dst+8,p);
 }
}
API int wtm_compress(const RGBA*rgba,int width,int height,int threads,B*out){
 if(!rgba||!out||width<1||height<1||width>8192||height>8192)return -1;
 w=width;h=height;image=rgba;blocks=out;
 int n=((w+3)/4)*((h+3)/4);
 pool(n,n>1024?threads:1,tile);
 blocks=NULL;image=NULL;return 16*n;
}
