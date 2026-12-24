// Fast screen-space proof of the generated surface. Uses actual atlas ownership and UVs.
#include "shared.h"
API int wtm_thumb(const Face*faces,const Tag*tags,int count,const float*eye,int w,int h,
                  int page,int tw,int th,const B*maps,float*depth,B*rgb){
 if(!faces||!tags||!eye||!maps||!depth||!rgb||count<1||tw<1||th<1||tw>4096||th>4096||
    w<32||h<32||w>4096||h>4096)return -1;
 V z=unit(v(eye[0],eye[1],eye[2]));
 V x=unit(cross(fabsf(z.z)>.99f?v(0,1,0):v(0,0,1),z)), y=cross(z,x);
 V L=unit(add(mad(mul(x,-.6f),y,.95f),mul(z,.64f))),H=unit(add(L,z));
 float x0=1e8f,y0=1e8f,x1=-1e8f,y1=-1e8f;
 FOR(i,count)FOR(k,3){
  V p=faces[i].v[k].p;
  float a=dot(x,p),b=dot(y,p);
  x0=fminf(a,x0);x1=fmaxf(a,x1);y0=fminf(b,y0);y1=fmaxf(b,y1);
 }
 float f=.895f*fminf(w/fmaxf(x1-x0,1e-7f),h/fmaxf(y1-y0,1e-7f));
 FOR(i,count){
  if(tags[i].page!=page)continue;
  const Vertex*t=faces[i].v;
  V n=unit(cross(sub(t[1].p,t[0].p),sub(t[2].p,t[0].p)));
  if(dot(n,z)<0)n=mul(n,-1.f);
  float u[3],v_[3],d[3];
  FOR(k,3){
   u[k]=(dot(x,t[k].p)-(x0+x1)*.5f)*f+w*.5f;
   v_[k]=h*.5f-(dot(y,t[k].p)-(y0+y1)*.5f)*f;
   d[k]=dot(z,t[k].p);
  }
  float a=u[1]-u[0],b=u[2]-u[0],c=v_[1]-v_[0],e=v_[2]-v_[0],det=a*e-b*c;
  if(fabsf(det)<1e-10f)continue;
  int l=(int)clamp(floorf(fminf(u[0],fminf(u[1],u[2]))),0,w),r=(int)clamp(ceilf(fmaxf(u[0],fmaxf(u[1],u[2]))),0,w);
  int m=(int)clamp(floorf(fminf(v_[0],fminf(v_[1],v_[2]))),0,h),q=(int)clamp(ceilf(fmaxf(v_[0],fmaxf(v_[1],v_[2]))),0,h);
  float lit=.68f+.62f*sat(dot(n,L))+.12f*n.z;
  float gleam=powf(sat(dot(n,H)),22.f),fres=powf(1-sat(dot(n,z)),3.f);
  EACH(j,m,q)EACH(k,l,r){
   float px=k+.5f-u[0],py=j+.5f-v_[0],s=(px*e-py*b)/det,tt=(py*a-px*c)/det,w0=1.f-s-tt;
   if(s<-.000001f||tt<-.000001f||w0<-.000001f)continue;
   int at=j*w+k;
   float zf=d[0]*w0+s*d[1]+tt*d[2];
   if(zf<=depth[at])continue;
   int tu=(int)clamp((t[0].u*w0+t[1].u*s+t[2].u*tt)*tw,0,tw-1);
   int tv=(int)clamp((1-t[0].v*w0-t[1].v*s-t[2].v*tt)*th,0,th-1);
   const B*tex=maps+(tu+tw*tv)*7;
   if(tex[3]<90)continue;
   float ao=tex[6]/255.f,metal=tex[5]/255.f,rough=tex[4]/255.f;
   float spec=(.32f+metal*.55f)*(1.f-.74f*rough)*(120*gleam+39*fres+22*sat(dot(n,L)));
   FOR(channel,3)rgb[at*3+channel]=(B)clamp((tex[channel]*lit+spec)*(.28f+.72f*ao)+.5f,0.f,255.f);
   depth[at]=zf;
  }
 }
 return 0;
}
