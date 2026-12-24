#pragma once
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stddef.h>
#ifdef _WIN32
# define WIN32_LEAN_AND_MEAN
# define NOMINMAX
# include <windows.h>
# define API __declspec(dllexport)
#else
# include <pthread.h>
# include <dlfcn.h>
# define API __attribute__((visibility("default")))
#endif
typedef uint32_t U;
typedef unsigned char B;
typedef struct {float x,y,z;} V;
typedef struct {V p;float u,v;} Vertex;
typedef struct {Vertex v[3];} Face;
typedef struct {int part,page,priority,assembly;} Tag;
// Per-texel measurements, with 1-based part identifiers (zero is unoccupied).
typedef struct { V p,n;float du,dv,edge,seam,bx,by,ao,contact;int owner,other; } Sample;
_Static_assert(sizeof(Sample)==64 && sizeof(Face)==60 && sizeof(Tag)==16,"Invalid compiler ABI");
#define FOR(i,n) for(int i=0;i<(int)(n);i++)
#define EACH(i,a,b) for(int i=(int)(a);i<(int)(b);i++)
#define TAU 6.2831853071795865f
#define PI 3.141592653589793f
static inline float clamp(float x,float a,float b){return fmaxf(a,fminf(x,b));}
static inline float sat(float x){return clamp(x,0,1);}
static inline float sq(float x){return x*x;}
static inline float frac(float x){return x-floorf(x);}
static inline float step3(float x){return x*x*(3-2*x);}
static inline float sm(float a,float b,float x){return step3(sat((x-a)/(b-a)));}
static inline float mix(float a,float b,float t){return a+(b-a)*t;}
static inline float fall(float d,float r){return sq(sat(1-fabsf(d)/r));}
static inline float hypot2(float a,float b){return sqrtf(a*a+b*b);}
static inline float line(float x,float radius,float pixel){return sm(radius+pixel*.65f,radius-pixel*.65f,fabsf(x));}
static inline V v(float x,float y,float z){return (V){x,y,z};}
static inline V add(V a,V b){return v(a.x+b.x,a.y+b.y,a.z+b.z);}
static inline V sub(V a,V b){return v(a.x-b.x,a.y-b.y,a.z-b.z);}
static inline V mul(V a,float f){return v(a.x*f,a.y*f,a.z*f);}
static inline V mad(V a,V b,float f){return v(a.x+b.x*f,a.y+b.y*f,a.z+b.z*f);}
static inline V blend(V a,V b,float f){return mad(a,sub(b,a),f);}
static inline V cross(V a,V b){return v(a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x);}
static inline float dot(V a,V b){return a.x*b.x+a.y*b.y+a.z*b.z;}
static inline float len(V a){return sqrtf(dot(a,a));}
static inline V unit(V a){return mul(a,1.f/fmaxf(len(a),1.e-18f));}
static inline float axis(V a,int i){return i==0?a.x:i==1?a.y:a.z;}
static inline V min3(V a,V b){return v(fminf(a.x,b.x),fminf(a.y,b.y),fminf(a.z,b.z));}
static inline V max3(V a,V b){return v(fmaxf(a.x,b.x),fmaxf(a.y,b.y),fmaxf(a.z,b.z));}
static inline U bits(U i){i^=i>>16;i*=0x7feb352d;i^=i>>15;i*=0x846ca68b;i^=i>>16;return i;}
static inline float rand01(U i){return (bits(i)>>8)*(1.f/16777216.f);}
static inline float white(U i){return 2*rand01(i)-1;}
static inline B pack(float a){return (B)(.5f+255*sat(a));}
static inline B byte(float a){return (B)(.5f+clamp(a,0,255));}
// API calls are serialized by the Python wrapper. Work inside a call is pixel-parallel.
typedef struct {int n,id,step;void (*task)(int,int);} Batch;
static void chunks(Batch *b){
 for(int i=512*b->id;i<b->n;i+=512*b->step)b->task(i,i+512>b->n?b->n:i+512);
}
#ifdef _WIN32
static DWORD WINAPI entry(LPVOID a){chunks(a);return 0;}
#else
static void *entry(void*a){chunks(a);return NULL;}
#endif
static inline void pool(int n,int threads,void(*task)(int,int)){
 if(threads<1)threads=1;
 if(threads>32)threads=32;
 Batch work[32];
#ifdef _WIN32
 HANDLE list[32];
#else
 pthread_t list[32];int started[32];
#endif
 FOR(i,threads)work[i]=(Batch){n,i,threads,task};
 EACH(i,1,threads){
#ifdef _WIN32
  list[i]=CreateThread(NULL,0,entry,&work[i],0,NULL);
  if(!list[i])chunks(&work[i]);
#else
  started[i]=pthread_create(&list[i],NULL,entry,&work[i])==0;
  if(!started[i])chunks(&work[i]);
#endif
 }
 chunks(&work[0]);
 EACH(i,1,threads){
#ifdef _WIN32
  if(list[i]){WaitForSingleObject(list[i],INFINITE);CloseHandle(list[i]);}
#else
  if(started[i])pthread_join(list[i],NULL);
#endif
 }
}
