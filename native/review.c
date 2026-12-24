// Orthographic part index map for offline decisions. Contains no class inference.
#include "shared.h"
typedef struct {B low,high,shade;} Preview;
API int wtm_review(const Face*faces,const int*parts,int count,int w,int h,const float*eye,Preview*out){
 if(!faces||!parts||!eye||!out||count<=0||w<16||h<16||w>4096||h>4096)return -1;
 V z=unit(v(eye[0],eye[1],eye[2]));
 V x=unit(cross(fabsf(z.z)>.99f?v(0,1,0):v(0,0,1),z)),y=cross(z,x);
 V L=unit(add(mad(mul(x,-.45f),y,.77f),mul(z,.71f)));
 float x0=1e8f,y0=1e8f,x1=-1e8f,y1=-1e8f;
 FOR(i,count)FOR(k,3){
  V p=faces[i].v[k].p;
  float a=dot(x,p),b=dot(y,p);
  x0=fminf(a,x0);x1=fmaxf(a,x1);y0=fminf(b,y0);y1=fmaxf(b,y1);
 }
 float factor=.917f*fminf(w/fmaxf(x1-x0,1e-7f),h/fmaxf(y1-y0,1e-7f));
 float*depth=malloc((size_t)w*h*sizeof(float));
 if(!depth)return -2;
 memset(out,0,(size_t)w*h*sizeof(Preview));FOR(i,w*h)depth[i]=-1.e19f;
 FOR(i,count){
  const Vertex*t=faces[i].v;
  V n=unit(cross(sub(t[1].p,t[0].p),sub(t[2].p,t[0].p)));
  B brightness=pack(.61f+.31f*dot(n,L)+.08f*fabsf(dot(n,z)));
  float u[3],v[3],d[3];
  FOR(k,3){u[k]=(dot(x,t[k].p)-(x0+x1)*.5f)*factor+w*.5f;
   v[k]=h*.5f-(dot(y,t[k].p)-(y0+y1)*.5f)*factor;d[k]=dot(z,t[k].p);}
  float a=u[1]-u[0],b=u[2]-u[0],c=v[1]-v[0],e=v[2]-v[0],det=a*e-b*c;
  if(fabsf(det)<1.e-10f)continue;
  int l=(int)clamp(floorf(fminf(u[0],fminf(u[1],u[2]))),0,w),r=(int)clamp(ceilf(fmaxf(u[0],fmaxf(u[1],u[2]))),0,w);
  int m=(int)clamp(floorf(fminf(v[0],fminf(v[1],v[2]))),0,h),q=(int)clamp(ceilf(fmaxf(v[0],fmaxf(v[1],v[2]))),0,h);
  int id=parts[i]+1;
  EACH(j,m,q)EACH(k,l,r){
   float px=k+.5f-u[0],py=j+.5f-v[0],s=(px*e-py*b)/det,t2=(py*a-px*c)/det;
   if(s<-.000001f||t2<-.000001f||s+t2>1.000001f)continue;
   int loc=j*w+k;
   float dist=d[0]+s*(d[1]-d[0])+t2*(d[2]-d[0]);
   if(dist>depth[loc]){
    out[loc]=(Preview){(B)(id&255),(B)(id>>8),brightness};
    depth[loc]=dist;
   }
  }
 }
 free(depth);return 0;
}
