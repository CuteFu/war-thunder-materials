// Triangle ray query with a scalar BVH for machines without Embree.
// Optional Embree 4 is resolved by absolute path. No third-party library is bundled.
#pragma once
#include "shared.h"
typedef struct {V a,d1,d2,c;} RTri;
typedef struct {V low,high;int start,n,left,right;} Node;
static RTri *tri;
static int *order;
static Node *tree;
static int next_node;
static int branch(int start,int count,int depth){
 int id=next_node++;
 Node*p=tree+id;
 V l=v(1e20f,1e20f,1e20f),h=mul(l,-1),a=l,b=h;
 EACH(i,start,start+count){
  RTri t=tri[order[i]];
  V p1=add(t.a,t.d1),p2=add(t.a,t.d2);
  l=min3(l,min3(t.a,min3(p1,p2)));h=max3(h,max3(t.a,max3(p1,p2)));
  a=min3(a,t.c);b=max3(b,t.c);
 }
 V pad=v(1e-5f,1e-5f,1e-5f);p->low=sub(l,pad);p->high=add(h,pad);
 p->start=start;p->n=count;
 if(count<=6||depth>=44)return id;
 V ext=sub(b,a);
 int k=ext.x>ext.y?0:1;if(ext.z>axis(ext,k))k=2;
 float split=(axis(a,k)+axis(b,k))*.5f;
 int mid=start;
 EACH(i,start,start+count)if(axis(tri[order[i]].c,k)<split){
  int tmp=order[i];order[i]=order[mid];order[mid++]=tmp;
 }
 if(mid<=start+count/32||mid>=start+count-count/32)mid=start+count/2;
 p->n=0;p->left=branch(start,mid-start,depth+1);
 p->right=branch(mid,count+start-mid,depth+1);
 return id;
}
static int build_tree(const Face*f,int num){
 tri=malloc(num*sizeof(RTri));tree=calloc(2*(size_t)num,sizeof(Node));order=malloc(num*sizeof(int));
 if(!tri||!order||!tree)return 0;
 FOR(i,num){
  V a=f[i].v[0].p,b=f[i].v[1].p,c=f[i].v[2].p;
  tri[i]=(RTri){a,sub(b,a),sub(c,a),mul(add(a,add(b,c)),1.f/3.f)};order[i]=i;
 }
 next_node=0;branch(0,num,0);return 1;
}
static inline V prod(V a,V b){return v(a.x*b.x,a.y*b.y,a.z*b.z);}
static inline float reciprocal(float a){return 1.f/(fabsf(a)>1.e-19f?a:copysignf(1.e-19f,a));}
static inline int traverse(V p,V dir,float near_t,float*limit){
 int found=-1,stack[64],depth=1;stack[0]=0;
 V inv=v(reciprocal(dir.x),reciprocal(dir.y),reciprocal(dir.z));
 while(depth){
  Node*n=tree+stack[--depth];
  V a=prod(sub(n->low,p),inv),b=prod(sub(n->high,p),inv);
  V lo=min3(a,b),hi=max3(a,b);
  if(fmaxf(fmaxf(lo.x,lo.y),fmaxf(lo.z,near_t))>fminf(fminf(hi.x,hi.y),fminf(hi.z,*limit)))continue;
  if(!n->n){stack[depth++]=n->left;stack[depth++]=n->right;continue;}
  EACH(j,n->start,n->start+n->n){
   int t=order[j];RTri*f=tri+t;V h=cross(dir,f->d2);float det=dot(f->d1,h);
   if(fabsf(det)<1.e-12f)continue;
   float invdet=1.f/det;V q=sub(p,f->a);float u=dot(q,h)*invdet;
   if(u<0||u>1)continue;
   V r=cross(q,f->d1);float w=dot(dir,r)*invdet;
   if(w<0||w+u>1)continue;
   float d=dot(f->d2,r)*invdet;
   if(d>=near_t&&d<*limit){*limit=d;found=t;}
  }
 }
 return found;
}
typedef struct {
 V org;float nearD;V dir;float time;float tfar;U mask,id,flags;
 V Ng;float u,v;U prim,geom,more[24];
} Ray;
#ifdef _WIN32
static HMODULE library;
#define FN(name) GetProcAddress(library,name)
#else
static void*library;
#define FN(name) dlsym(library,name)
#endif
static void *scene,*device;
static void (*intersect)(void*,Ray*,void*);
static void (*release_s)(void*),(*release_d)(void*);
static void trace_close(void){
 if(scene&&release_s)release_s(scene);
 if(device&&release_d)release_d(device);
 if(library){
#ifdef _WIN32
  FreeLibrary(library);
#else
  dlclose(library);
#endif
 }
 intersect=NULL;scene=NULL;device=NULL;library=NULL;
 free(tri);free(tree);free(order);tri=NULL;tree=NULL;order=NULL;
}
static int load_accel(const char*path,const Face*f,int count){
 if(!path||!*path)return 0;
#ifdef _WIN32
 wchar_t wpath[32768];
 if(!MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,path,-1,wpath,32768))return 0;
 library=LoadLibraryExW(wpath,NULL,LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
#else
 library=dlopen(path,RTLD_NOW|RTLD_LOCAL);
#endif
 if(!library)return 0;
 #define RTC(ret,name,...) ret(*name)(__VA_ARGS__)=(void*)FN(#name);if(!name)return 0
 RTC(void*,rtcNewDevice,const char*);RTC(void*,rtcNewScene,void*);
 RTC(void*,rtcNewGeometry,void*,int);RTC(int,rtcGetDeviceError,void*);
 RTC(void*,rtcSetNewGeometryBuffer,void*,int,U,int,size_t,size_t);
 RTC(void,rtcCommitGeometry,void*);RTC(U,rtcAttachGeometry,void*,void*);
 RTC(void,rtcReleaseGeometry,void*);RTC(void,rtcCommitScene,void*);
 RTC(intptr_t,rtcGetDeviceProperty,void*,int);
 intersect=(void*)FN("rtcIntersect1");release_s=(void*)FN("rtcReleaseScene");release_d=(void*)FN("rtcReleaseDevice");
 if(!intersect||!release_s||!release_d)return 0;
 device=rtcNewDevice(NULL);if(!device||rtcGetDeviceProperty(device,1)!=4)return 0;
 scene=rtcNewScene(device);void*g=rtcNewGeometry(device,0);
 if(!scene||!g){if(g)rtcReleaseGeometry(g);return 0;}
 V *vtx=rtcSetNewGeometryBuffer(g,1,0,0x9003,sizeof(V),3*(size_t)count);
 U *idx=rtcSetNewGeometryBuffer(g,0,0,0x5003,sizeof(U)*3,count);
 if(!vtx||!idx||rtcGetDeviceError(device)){rtcReleaseGeometry(g);return 0;}
 FOR(i,count)FOR(j,3){vtx[3*i+j]=f[i].v[j].p;idx[3*i+j]=3*i+j;}
 rtcCommitGeometry(g);rtcAttachGeometry(scene,g);rtcReleaseGeometry(g);rtcCommitScene(scene);
 return rtcGetDeviceError(device)==0;
}
static inline int hit(V p,V dir,float near_t,float*limit){
 if(!intersect)return traverse(p,dir,near_t,limit);
 _Alignas(16) Ray r={.org=p,.nearD=near_t,.dir=dir,.tfar=*limit,.mask=~0u,.geom=~0u};
 intersect(scene,&r,NULL);*limit=r.tfar;
 return r.geom==~0u?-1:(int)r.prim;
}
