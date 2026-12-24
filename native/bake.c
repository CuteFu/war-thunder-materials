#include "shared.h"
#include "trace.h"
typedef struct {V n;float crease[3];} Basis;
typedef struct {int32_t val[3];} QPoint;
typedef struct {QPoint a,b;int index,assembly;} Edge;
static const Face *face;
static const Tag *tag;
static int num,nsamples;
static Basis *basis;
static V directions[256];
static Sample *buf;
static float horizon;
static inline V at(int i,int j){return face[i].v[j%3].p;}
static QPoint qpoint(V p,float tol){return (QPoint){{(int)roundf(p.x/tol),(int)roundf(p.y/tol),(int)roundf(p.z/tol)}};}
static int edge_cmp(const void*aa,const void*bb){
 const Edge*a=aa,*b=bb;
 if(a->assembly!=b->assembly)return a->assembly<b->assembly?-1:1;
 int r=memcmp(&a->a,&b->a,sizeof(QPoint));return r?r:memcmp(&a->b,&b->b,sizeof(QPoint));
}
static int creases(float tolerance){
 Edge *edges=malloc(sizeof(Edge)*3*(size_t)num);basis=calloc(num,sizeof(Basis));
 if(!edges||!basis){free(edges);return 0;}
 FOR(i,num){
  basis[i].n=unit(cross(sub(at(i,1),at(i,0)),sub(at(i,2),at(i,0))));
  FOR(j,3){
   QPoint a=qpoint(at(i,j+1),tolerance),b=qpoint(at(i,j+2),tolerance);
   if(memcmp(&a,&b,sizeof(a))>0){QPoint tmp=a;a=b;b=tmp;}
   edges[3*i+j]=(Edge){a,b,3*i+j,tag[i].assembly};
  }
 }
 qsort(edges,3*(size_t)num,sizeof(Edge),edge_cmp);
 for(int a=0,b;a<3*num;a=b){
  b=a+1;while(b<3*num&&!edge_cmp(edges+a,edges+b))b++;
  if(b-a>32)continue; // non-manifold pile-up (often repeated flat exports)
  EACH(k,a,b){
   int i=edges[k].index/3,j=edges[k].index%3;V n=basis[i].n;
   V A=at(i,j+1),B=at(i,j+2);
   float cosine=-2,sgn=0;
   EACH(l,a,b)if(k!=l){
    int f=edges[l].index/3,g=edges[l].index%3;
    if(f==i||len(sub(at(f,g+1),A))<len(sub(at(f,g+1),B)))continue;
    float dotN=dot(n,basis[f].n);
    if(dotN<-.995f||dotN<=cosine)continue;
    cosine=dotN;sgn=dot(n,sub(at(f,g),mul(add(A,B),.5f)));
   }
   float clear=sm(.986f,.24f,cosine);
   basis[i].crease[j]=cosine<-1?.75f:(cosine>.98f?0:(sgn>tolerance*.2f?-1.f:1.f)*(.15f+.85f*clear));
  }
 }
 free(edges);return 1;
}
API void wtm_end(void){
 trace_close();free(basis);basis=NULL;face=NULL;tag=NULL;num=0;buf=NULL;
}
// f and t are owned by the caller until wtm_end(). Return 1 scalar, 2 Embree.
API int wtm_begin(const Face*f,const Tag*t,int count,float tolerance,const char*embree){
 wtm_end();
 if(count<1||count>20000000||!f||!t||tolerance<1e-6f)return -1;
 face=f;tag=t;num=count;
 if(!creases(tolerance)){wtm_end();return -2;}
 if(load_accel(embree,f,count))return 2;
 trace_close();
 if(!build_tree(f,count)){wtm_end();return -2;}
 return 1;
}
static void cast(int lo,int hi){
 EACH(i,lo,hi){
  Sample*s=buf+i;if(!s->owner)continue;
  V n=s->n;
  V t=unit(cross(fabsf(n.z)>.9f?v(0,1,0):v(0,0,1),n)),b=cross(n,t);
  float phase=TAU*rand01(i+22159u);
  V u=mad(mul(t,cosf(phase)),b,sinf(phase)),w=cross(n,u);
  float eps=clamp(.16f*fminf(s->du,s->dv),.000045f,.0011f);
  V p=mad(s->p,n,eps);float open=0,contact=0;
  int assembly=s->other; // transient until this pass finishes
  s->other=0;
  FOR(j,nsamples){
   V q=directions[j],dir=mad(mad(mul(u,q.x),w,q.y),n,q.z);
   float distance=horizon;
   int f=hit(p,dir,.25f*eps,&distance);
   if(f<0||f>=num)continue;
   float weight=(tag[f].assembly!=assembly)?.29f:1.f;
   open+=weight*(1-distance/horizon)/(1+4.2f*distance/horizon);
   contact+=weight*sq(sat(1-distance/(.136f*horizon)))/(1+22*distance/horizon);
  }
  s->ao=sat(1-open/nsamples);s->contact=sat(contact/nsamples);
 }
}
API int wtm_bake(int page,int W,int H,int rays,int threads,float radius,Sample*dst,int*conflict){
 if(!face||!tag||!basis||!dst||!conflict||W<=0||H<=0||(int64_t)W*H>67108864||rays<1||rays>256||radius<.001f)return -1;
 int N=W*H;
 // 0 marks empty. Prefer higher priority, then the lowest index deterministically.
 int *winner=calloc(N,sizeof(int));if(!winner)return -2;
 memset(dst,0,sizeof(Sample)*(size_t)N);memset(conflict,0,sizeof(int)*(size_t)N);
 int coverage=0;
 FOR(i,num){
  if(tag[i].page!=page)continue;
  const Vertex *p=face[i].v;
  V e1=sub(p[1].p,p[0].p),e2=sub(p[2].p,p[0].p),n=basis[i].n;
  float qx[3],qy[3];
  FOR(k,3){qx[k]=p[k].u*W;qy[k]=(1-p[k].v)*H;}
  float a=qx[1]-qx[0],b=qx[2]-qx[0],c=qy[1]-qy[0],d=qy[2]-qy[0],det=a*d-b*c;
  if(fabsf(det)<1e-7f||dot(n,n)<.2f)continue;
  float amin=fminf(qx[0],fminf(qx[1],qx[2])),amax=fmaxf(qx[0],fmaxf(qx[1],qx[2]));
  float bmin=fminf(qy[0],fminf(qy[1],qy[2])),bmax=fmaxf(qy[0],fmaxf(qy[1],qy[2]));
  V dx=mul(sub(mul(e1,d),mul(e2,c)),1/det),dy=mul(sub(mul(e2,a),mul(e1,b)),1/det);
  V T=unit(dx),B=unit(cross(n,T));if(dot(B,dy)>0)B=mul(B,-1);
  float du=len(dx),dv=len(dy),area=len(cross(e1,e2)),altitude[3];V out[3];
  FOR(j,3){
   V edge=sub(at(i,j+2),at(i,j+1));altitude[j]=area/fmaxf(1e-10f,len(edge));
   out[j]=unit(cross(edge,n));
  }
  int x0=(int)clamp(floorf(amin),0,W),x1=(int)clamp(ceilf(amax),0,W);
  int y0=(int)clamp(floorf(bmin),0,H),y1=(int)clamp(ceilf(bmax),0,H);
  EACH(y,y0,y1)EACH(x,x0,x1){
   float px=x+.5f-qx[0],py=y+.5f-qy[0];
   float r=(d*px-b*py)/det,s=(a*py-c*px)/det,m=1-r-s;
   float interior=fminf(m,fminf(r,s));if(interior<-.000002f)continue;
   int idx=x+y*W,old=winner[idx]-1;
   if(old>=0){
    int loses=tag[i].priority<tag[old].priority||
              (tag[i].priority==tag[old].priority&&tag[i].part>=tag[old].part);
    if(interior>.00005f){
     int a=tag[old].part+1,b=tag[i].part+1;
     // Remember a competing owner even on repeated islands within a single part.
     if(a!=b||!conflict[idx])conflict[idx]=loses?b:a;
    }
    if(loses)continue;
   }else coverage++;
   winner[idx]=i+1;
   Sample*o=dst+idx;
   *o=(Sample){.p=mad(mad(p[0].p,e1,r),e2,s),.n=n,.du=du,.dv=dv,
              .edge=1,.seam=1,.owner=tag[i].part+1,.other=tag[i].assembly};
   float bary[3]={m,r,s};
   FOR(j,3){
    float g=basis[i].crease[j];if(fabsf(g)<.01f)continue;
    float dist=fmaxf(0,bary[j])*altitude[j];
    float scaled=dist/(.52f+.48f*fabsf(g))+(1-fabsf(g))*.009f;
    if(g>0)o->edge=fminf(o->edge,scaled);else o->seam=fminf(o->seam,scaled);
    float amp=fall(dist,fmaxf(.0038f,1.28f*fmaxf(du,dv)))*g*.48f;
    o->bx+=dot(T,out[j])*amp;o->by+=dot(B,out[j])*amp;
   }
  }
 }
 free(winner);
 FOR(i,rays){float k=(i+.5f)/rays,a=TAU*.61803399f*i;directions[i]=v(cosf(a)*sqrtf(k),sinf(a)*sqrtf(k),sqrtf(1-k));}
 horizon=radius;nsamples=rays;buf=dst;
 pool(N,threads,cast);buf=NULL;
 FOR(i,N)dst[i].other=conflict[i];
 return coverage;
}
