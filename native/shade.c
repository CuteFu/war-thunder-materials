#include "shared.h"
/*
 Physical dimensions are metres. Colour controls are display-referred RGB bytes.
 Coating, wear and deposits have separate seeds and controls. A palette change
 cannot move the wear mask or silently repaint materials without a paint layer.
*/
typedef struct {
 V color,under,primer,center,halfsize;
 float type,coated,rough,metal,grain,variation,wear,soil,wet,rust,underMetal;
 float feature,axis,tire,scale,roughOffset,alpha;
} Rule;
typedef struct {
 V colors[4],dustColor,mudColor,rustColor,saltColor;
 float colorsN,pattern,motif,softness,gloss,aging;
 float dust,mud,rain,snow,salt,abrasive,humid,settling;
 float exposure,damage,dirt,oxidation,grease,fade;
 float windX,windY,splashHeight,grainSize,waterline;
 U seed;
} Settings;
typedef struct {
 V c;
 float height,rough,metal,ao,opacity,wear,dirt,snow,wet,rust,grain;
} Surface;
typedef struct {B color[3],alpha,n[3],rough,metal,ao,wear,dirt,snow,wet,rust,coverage;} Pixel;
_Static_assert(sizeof(Pixel)==16,"Pixel ABI");
enum { PAINT,ALLOY,RUBBER,GLASS,CLOTH,PLASTIC,WOOD,GRIP,CABLE,SCREEN };
enum { PLAIN,SKIRT,TOP,ROADWHEEL,TRACK,EXHAUST,WELD,LENS,WRAP,CONNECTOR,LEADING,ROTOR,WATERLINE };
static int W,H,N;
static const Rule*rules;
static const Settings*st;
static const Sample*map;
static const Sample*unpatched;
static Surface*fx;
static Pixel*output;

static inline float value(int x,int y,int z,U seed){
 return white((seed+((U)x*31337u))^((U)y*7669u)^((U)z*124057u));
}
static inline float noise(float x,float y,float z,U k){
 int a=(int)floorf(x),b=(int)floorf(y),c=(int)floorf(z);
 x=step3(x-a);y=step3(y-b);z=step3(z-c);
 float d=mix(mix(value(a,b,c,k),value(a+1,b,c,k),x),mix(value(a,b+1,c,k),value(a+1,b+1,c,k),x),y);
 float e=mix(mix(value(a,b,c+1,k),value(a+1,b,c+1,k),x),mix(value(a,b+1,c+1,k),value(a+1,b+1,c+1,k),x),y);
 return mix(d,e,z);
}
static inline float n3(V p,float f,U k){
 return noise((.80f*p.x+.6f*p.y)*f+1.762f,(-.48f*p.x+.64f*p.y-.6f*p.z)*f-4.123f,(-.36f*p.x+.48f*p.y+.8f*p.z)*f+2.731f,k);
}
static inline float fb(V p,float f,U k){
 return n3(p,f,k)*.57f+n3(p,f*2.153f,k+121)*.28f+n3(p,f*4.697f,k+817)*.15f;
}
static inline V shift(V c,float val){return add(c,v(val,val,val));}
static inline void layer(Surface*s,V col,float rough,float metal,float t){
 t=sat(t);s->c=blend(s->c,col,t);s->rough=mix(s->rough,rough,t);s->metal=mix(s->metal,metal,t);
}
static inline float repeat(float p,float pitch){return (frac(p/pitch+.5f)-.5f)*pitch;}
static inline int valid(const Sample*r,const Sample*s){
 V d=sub(r->p,s->p);
 return r->owner==s->owner&&dot(r->n,s->n)>.60f&&dot(d,d)<sq(.001f+2.9f*fmaxf(r->du,r->dv));
}
static V pigment(V p,float px){
 int mode=(int)st->pattern,n=(int)st->colorsN;
 const V*colors=st->colors;
 if(n==1||mode==0)return colors[0];
 float f=1/st->motif;V q=mul(p,f);
 U seed=st->seed+221u;
 float soft=fmaxf(.004f,st->softness+px*f*.95f);
 if(mode==2){ // independent block grid, sampled in object space
  float density=22;
  q=v(floorf(q.x*density)/density,floorf(q.y*density)/density,floorf(q.z*density)/density);
  soft=.0001f;
 }
 float a=fb(q,1.34f,seed),b=fb(add(q,v(.67f,1.12f,-.3f)),1.96f,seed+718),c=fb(q,2.41f,seed+67003);
 if(mode==2){a+=.147f*n3(q,15,seed);b+=.162f*n3(q,18,seed+34);c+=.11f*n3(q,19,seed+11);}
 if(mode==3){ // hard-edged disruptive bands
  float u=frac(q.x*.87f+.37f*q.y+.56f*q.z+.11f*floorf(q.z*1.72f));
  V tint=colors[0];float offset=.37f;
  for(int i=1;i<n;i++){tint=blend(tint,colors[i],sm(offset-soft,offset+soft,u));offset+=.63f/(n-1);}
  return tint;
 }
 if(mode==4){ // long serpentine strokes
  a=.40f*cosf(TAU*(q.x*.71f+.39f*q.z+.26f*q.y+.57f*a))+.14f*b;
  b=.34f*cosf(TAU*(q.y*.74f+q.x*.22f+.55f*q.z+.5f*b))+.22f*c;
 }
 float left=n==2?.028f:.106f;
 V tint=blend(colors[0],colors[1],sm(left-soft,left+soft,a));
 if(n>2)tint=blend(tint,colors[2],sm(.197f-soft,.197f+soft,b+.06f*a));
 if(n>3)tint=blend(tint,colors[3],sm(.294f-soft,.294f+soft,c-.2f*b));
 return tint;
}
static float scratches(float along,float h,float px,float grit,U seed,float scale,float*polish){
 float score=0,trace=0;
 float x=along/scale,y=h/scale,cell=.295f;
 int col=(int)floorf(x),row=(int)floorf(y/cell);
 EACH(j,row-1,row+2)EACH(i,col-1,col+2){
  U k=bits((U)i*7337u+(U)j*556589u+seed);
  if(rand01(k+33)<.30f)continue;
  float L=.097f+.47f*rand01(k+49),a=i+rand01(k+10),b=(j+rand01(k+12))*cell;
  float t=(x-a)/L;if(fabsf(t)>1.05f)continue;
  float path=t*L*.127f*white(k+63)+.013f*white(k+87)*t*t;
  path+=.0031f*sinf(x*23+12*rand01(k+11))+.0019f*noise(x*71,b,9.9f,seed+7);
  float taper=sm(1,.61f,fabsf(t)),cut=.0014f+.00285f*sq(rand01(k+17));
  float reach=.55f+.45f*rand01(k+13),d=y-b-path+.0013f*grit;
  float profile=line(d,cut*(1-.64f*t*t),px/scale);
  if(rand01(k+64)>.53f){
   float side=white(k+184)>.0f?1:-1;
   float h1=.009f+.011f*rand01(k+115),h2=.024f+.042f*rand01(k+82);
   profile+=line(d+side*(h1+.010f*t),.0023f,px/scale)*sm(.82f,.44f,fabsf(t-.12f))*.73f;
   profile+=line(d+side*(h2-.016f*t),.0018f,px/scale)*sm(.53f,.29f,fabsf(t+.33f))*.55f;
  }
  float phase=noise(x*31,y*12,3.6f,seed+2135)+grit*.83f;
  score=fmaxf(score,profile*taper*reach*sm(-.63f,.26f,phase));
  trace=fmaxf(trace,sm(.023f,.0002f,fabsf(d))*(.63f+.33f*phase)*taper*reach);
 }
 *polish=fmaxf(*polish,trace);return score;
}
static float pocks(float x,float y,float scale,float px,U key){
 float a=x/scale,b=y/scale;int ix=(int)floorf(a),iy=(int)floorf(b);
 U seed=bits((U)ix*53177+(U)iy*617251+key);
 if(rand01(seed+7)<.39f)return 0;
 float X=frac(a)-.18f-.64f*rand01(seed+1),Y=frac(b)-.18f-.64f*rand01(seed+2);
 return line(hypot2(X*.86f,Y),.046f+.129f*sq(rand01(seed+5)),px/scale);
}

// Bilateral AO smoothing. Stay on the same part and side of an island.
static void shade(int i){
 const Sample*m=map+i;if(!m->owner)return;
 const Rule*r=rules+m->owner-1;
 const Settings*k=st;
 Surface*s=fx+i;
 V p=m->p,n=m->n;
 int X=i%W,Y=i/W,kind=(int)r->type,feat=(int)r->feature;
 float ao=m->ao*3,ct=m->contact*3,total=3;
 EACH(dy,-1,2)EACH(dx,-1,2){
  if(!(dx||dy)||X+dx<0||X+dx>=W||Y+dy<0||Y+dy>=H)continue;
  const Sample*o=m+dy*W+dx;if(!valid(m,o))continue;
  float w=(dx&&dy)?.6f:1;total+=w;ao+=w*o->ao;ct+=w*o->contact;
 }
 ao/=total;ct/=total;
 U base=k->seed,wearKey=base+109307u,depositKey=base+346801u;
 float px=clamp(sqrtf(m->du*m->dv),.00008f,.04f);
 float coarse=fb(p,1.95f,base),mid=fb(p,11.25f,base+207),mesh=n3(p,83,base+317),fine=n3(p,155,base+569);
 float random=white(i+base+831u),gr=.58f*fine+.42f*random;
 float grain=.43f*mid+.49f*mesh+.61f*fine+.34f*random;
 float upper=sm(.28f,.96f,n.z),vertical=1-sm(.40f,.85f,fabsf(n.z));
 float low=sm(k->splashHeight*1.38f,.14f*k->splashHeight,p.z),nearGround=sm(1.45f,.13f,p.z);
 float crease=fall(m->seam,.028f),ridge=fall(m->edge,.036f);
 float occ=sat((1-ao)*1.07f+ct*.16f+crease*.12f);
 float cavity=sat(1.46f*ct+.49f*crease+.21f*occ);
 float side=fabsf(n.y)>fabsf(n.x);
 float a=fabsf(n.z)>.70f?p.x:(side?p.x:p.y),b=fabsf(n.z)>.70f?p.y:p.z;
 float runoff=noise(p.x*45+.23f*mid,p.y*44,p.z*3.77f+1.2f,depositKey);
 float flow=noise(p.x*18.5f,p.y*18.9f,p.z*2.32f,depositKey+13);
 float streak=(runoff*.56f+flow*.44f)*vertical;
 float stains=sm(.20f,.82f,streak+.25f*coarse);
 float local=white((U)m->owner*1823+base+17);
 float tone=(7.95f*coarse+4.6f*mid+mesh*2.3f+gr*4.6f+1.67f*local)*r->variation;
 int paint=r->coated>.5f;
 V pigmentColor=paint?pigment(p,px):r->color;
 float finish=r->rough+r->roughOffset+(paint?k->gloss:0.f);
 *s=(Surface){.c=shift(pigmentColor,tone),.rough=finish+r->variation*(.072f*coarse+.065f*mid+.042f*fine+.046f*random),
 .metal=r->metal,.opacity=r->alpha,.ao=clamp(1-.98f*occ,.2f,1),
 .height=r->grain*(.000128f*mesh+.000158f*gr+.00026f*mid),.grain=.016f*r->grain};
 float tire=0,rim=0,hub=0,heat=0;
 if(feat==ROADWHEEL){
  int l=((int)r->axis+1)%3,j=(l+1)%3;
  V q=sub(p,r->center);
  float radius=fmaxf(.0001f,(axis(r->halfsize,j)+axis(r->halfsize,l))*.5f);
  float radial=hypot2(axis(q,l),axis(q,j))/radius,dr=px/radius;
  float bead=line(radial-r->tire,.018f,dr);
  rim=line(radial-r->tire+.019f,.024f,dr)*sat(.72f+.83f*grain+.34f*mid);
  tire=sm(r->tire-.78f*dr,r->tire+.78f*dr,radial);
  float ring=line(radial-r->tire-.047f,.008f,dr)+line(radial-.927f,.008f,dr);
  s->height+=.00095f*ring-.00176f*bead+.00076f*rim;
  s->ao*=1-.22f*bead;
  hub=sm(.39f,.12f,radial);
 }
 if(kind==CLOTH||feat==WRAP){
  float wrinkle=sinf((a+b*.41f)*84+noise(a*8,b*9,p.z*11,base)*2.6f)+.35f*cosf(b*159+mid);
  float weave=sinf(TAU*(a+b*.57f)*276.f)*cosf(TAU*(b-a*.57f)*276.f)*sm(.004f,.0007f,px);
  s->c=shift(s->c,wrinkle*3+weave*8+4*ridge);
  s->height+=.00038f*wrinkle+.00012f*weave;s->grain+=.031f;
 }else if(kind==WOOD){
  float rings=noise(a*2,b*52+mid*.7f,p.z*8,base+99);
  float fibre=sinf(316*b+4*rings+mid*1.47f)+rings;
  s->c=shift(s->c,13*fibre);s->height+=.00023f*fibre;
 }else if(kind==CABLE){
  float turns=sinf(TAU*(p.x*49.6f+p.z*17.8f+p.y*21.3f)/r->scale);
  s->c=shift(s->c,10*turns);s->height+=.00071f*turns;
 }else if(kind==GRIP){
  float grit=n3(p,342,base+819);
  s->c=shift(s->c,7*grit+6*random);s->height+=.00041f*grit+.00024f*gr;s->grain+=.058f;
 }else if(kind==GLASS){
  float rib=feat==LENS?sinf(420*b/r->scale):0;
  s->c=shift(s->c,6*mid+9*rib+3*coarse);
  s->height=.000062f*rib;s->grain=.0025f;
 }else if(kind==SCREEN){
  float step=.028f*r->scale;
  float d=fminf(fabsf(repeat(a+b,step)),fabsf(repeat(a-b,step)));
  float mask=line(d,.105f*step,px);
  s->opacity*=mask;s->height+=.00096f*mask;
 }else if(kind==RUBBER){
  s->height+=.000062f*sinf(TAU*b*89);
 }
 if(feat==WELD){
  float bead=.77f+.23f*cosf(702*axis(p,(int)r->axis)+.77f*mesh);
  s->height+=.00208f*bead;s->c=shift(s->c,18*bead-7);
 }
 if(feat==EXHAUST)heat=sm(-.88f,.52f,coarse+.47f*mid+.28f*grain);
 // All damage is calculated without looking at the selected paint or weather.
 float polish=0,cut=0,dose=k->damage*r->wear;
 if(paint||kind==ALLOY||kind==PLASTIC||kind==RUBBER){
  float prop=feat==SKIRT?1.f:feat==TOP?.68f:.52f;
  cut=scratches(a,b,px,grain,wearKey+(n.y>0?231u:456u),r->scale,&polish)*prop;
  if(feat==SKIRT||feat==TOP)
   cut=fmaxf(cut,scratches(a,b,px,fine,wearKey+409u,r->scale*.65f,&polish)*.82f*(feat==TOP?.65f:nearGround));
  polish*=prop;
 }
 float roughSpot=sm(.24f,.91f,grain+.3f*mid-.31f*coarse);
 float abrasion=.55f*ridge+.26f*sm(.023f,.001f,m->edge)+.21f*mid+.36f*grain;
 float broken=sm(-.73f,.46f,grain+.51f*mid+.31f*coarse);
 float nick=fmaxf(.00022f,.0058f*(.92f+.54f*mid+.31f*coarse+.47f*grain)*sqrtf(dose));
 float burnish=line(m->edge,nick,.0011f+px)*(.31f+.58f*broken+.14f*nearGround);
 float scuff=(feat==SKIRT?.22f*nearGround:0)*sm(.36f,.77f,.56f*mid+.43f*fine+.29f*mesh+.16f*random);
 float chip=sm(.65f,1.06f,abrasion)*sm(.042f,.004f,m->edge)*.81f;
 chip+=sm(.91f,1.29f,grain+ridge*.22f)*(.13f+.17f*nearGround)+.28f*roughSpot*ridge;
 chip+=.67f*burnish+.18f*ridge*broken+.98f*cut+scuff+.63f*rim;
 if(feat==TRACK)chip+=.51f*sm(.6f,.96f,fabsf(n.z))+.23f*ridge;
 // Additional patterns are opt-in. Geometry is in metres, positive forward for leading edges.
 if(feat==LEADING){
  float incident=sm(.04f,.78f,axis(n,(int)r->axis));
  chip+=incident*(.35f+.45f*ridge)*sat(.71f+.62f*grain);
 }
 if(feat==ROTOR){
  int l=((int)r->axis+1)%3,j=(l+1)%3;
  V radial=sub(p,r->center);
  float span=fmaxf(.0001f,fmaxf(axis(r->halfsize,l),axis(r->halfsize,j)));
  float tip=sm(.42f,1.01f,hypot2(axis(radial,l),axis(radial,j))/span);
  chip+=tip*(.22f+.67f*ridge+.3f*(1-fabsf(axis(n,(int)r->axis))))*sat(.69f+.48f*grain);
 }
 float wear=sat(chip*dose)*(1-tire);
 float exposed=paint?sat(sm(.26f,.94f,wear)+.37f*dose*cut+.22f*burnish*dose)*(1-tire):wear;
 s->wear=wear;
 s->rough-=(.127f*polish+.107f*ridge*broken)*sat(dose);
 s->height-=(.00113f*cut+.00054f*chip)*sat(dose);
 if(paint){
  float fade=k->fade*k->aging*(.31f+.55f*upper+.28f*coarse+.22f*mid);
  s->c=blend(s->c,v(208,203,177),sat(fade*.17f));
  s->c=shift(s->c,(ridge*9+polish*11+scuff*14)*sat(dose));
  layer(s,shift(r->primer,mesh*8+random*5),.711f,.025f,sat(wear*1.6f));
  layer(s,shift(r->under,15*mid+9*fine+11*random+10*ridge),.323f+.12f*fine,r->underMetal,exposed);
 }else if(kind==ALLOY||kind==CABLE){
  layer(s,shift(r->under,9*mesh+7*gr),.315f,r->underMetal,wear);
 }else s->c=shift(s->c,wear*(kind==GLASS?3:14));
 if(tire>0)layer(s,shift(v(36,36,34),mid*6+gr*5),.798f,0,tire);
 if(heat>0)layer(s,shift(v(39,35,33),mesh*8),.72f,.17f,heat*k->exposure*.81f);
 // Gravity streaking, wind, mud thrown from below and snow deposited from above.
 float surface=k->exposure,store=k->dirt*r->soil;
 float wind=sat(.5f-.5f*(n.x*k->windX+n.y*k->windY));
 float shelter=sat(.24f+.76f*ao+.43f*ridge);
 float sediment=fb(p,6.17f/k->grainSize,depositKey+409);
 float grit=noise(p.x*6,p.y*8,p.z*18+.6f*coarse,depositKey+105);
 float tide=low*sm(-.61f,.62f,grit+.64f*mid+.57f*sediment);
 float spit=pocks(a,b,.063f*k->grainSize,px,depositKey+29)*low;
 float splash=low*sm(.63f,.09f,p.z/k->splashHeight-.143f*sediment-.065f*grain-.12f*grit);
 float apron=feat==SKIRT?(.14f*low+.08f*tide):feat==TRACK?.28f:0;
 float deposit=store*(.87f+.24f*wind-.28f*exposed);
 float dust=k->dust*deposit*sat(.067f+.072f*upper*k->settling+.102f*low+.075f*stains+.037f*coarse+.046f*sediment+.039f*mesh+.12f*ridge+.28f*cavity+apron+.097f*spit);
 float mud=k->mud*deposit*sat(.067f*cavity+.79f*splash+.41f*spit+.29f*tide+.09f*stains+apron+.053f*sediment);
 float salt=sat(k->salt*store*(.041f+.21f*stains+.12f*upper+.13f*low+.41f*cavity+.14f*sm(.33f,.92f,sediment+gr)));
 if(feat==WATERLINE){
  float height=p.z-k->waterline+.054f*coarse+.012f*mid;
  float band=fall(height,.27f+.09f*coarse)*vertical;
  float below=sm(.025f,-.055f,height);
  layer(s,shift(v(102,53,45),9*mid+4*grain),.68f,.02f,below*(1-exposed));
  layer(s,shift(v(64,70,46),9*sediment+3*gr),.84f,.01f,band*sat(.55f*surface+.18f*sediment));
  salt=sat(salt+band*k->salt*store*sat(.65f+mid*.3f));mud*=1-below;dust*=1-below;
 }
 float oxide=(paint?exposed:1.f)*r->rust*(1-tire);
 s->rust=sat(oxide*k->oxidation*(.16f+.48f*k->humid+.37f*k->salt)*(.39f+.55f*grain+.57f*sediment+1.24f*cavity+.22f*low));
 layer(s,shift(k->rustColor,mesh*12+grain*9),.79f,.058f,s->rust);
 float oil=sat((.77f*crease+.73f*cavity+.14f*occ+.115f*stains+.56f*hub+.18f*(feat==CONNECTOR))*k->grease*r->soil);
 layer(s,shift(v(25,23,20),5*fine),.397f,.07f,oil*.63f);
 s->rough+=.062f*crease+.029f*k->abrasive*surface*wind;
 s->c=shift(s->c,streak*3.65f*store);
 layer(s,shift(k->dustColor,11*coarse+6*mesh+6*random),.88f,0,dust);
 layer(s,shift(k->mudColor,17*grit+11*mesh+9*sediment),.78f,0,mud);
 layer(s,shift(k->saltColor,11*fine),.87f,0,salt);
 s->dirt=sat(dust+mud+salt+.18f*oil);
 s->height+=.0004f*dust*mesh+mud*(.0017f+.00113f*grit+.00069f*gr)+.00027f*salt+.00031f*s->rust;
 s->wet=sat(k->rain*r->wet*surface*(.34f+.48f*upper+.24f*cavity+.31f*stains+.25f*sediment+.34f*mud));
 s->c=mul(s->c,1-.14f*cavity-.072f*occ-.27f*s->wet);
 s->rough=mix(s->rough,.178f,s->wet);
 s->snow=sat(k->snow*store*shelter*sm(.12f,.79f,n.z+.26f*sediment+.13f*grain)*(.92f+.42f*sediment+.22f*mid+.17f*cavity));
 layer(s,shift(v(216,224,227),10*sediment+7*random),.81f,0,s->snow);
 s->height+=s->snow*(.0048f+.0015f*sediment+.0004f*grain);
 s->grain+=.012f*s->snow;
}

static inline int touched(int i){return !unpatched||map[i].owner!=unpatched[i].owner;}
static void texture(int lo,int hi){EACH(i,lo,hi)if(touched(i))shade(i);}
static inline float h(int i,int j){return valid(map+i,map+j)?fx[j].height:fx[i].height;}
static void encode(int lo,int hi){
 EACH(i,lo,hi){
  if(!touched(i))continue;
  int x=i%W,y=i/W;const Sample*m=map+i;
  if(!m->owner){output[i]=(Pixel){.n={128,128,255},.ao=255,.rough=176};continue;}
  Surface s=fx[i];
  int l=x?i-1:i,r=x<W-1?i+1:i,u=y?i-W:i,d=y<H-1?i+W:i;
  float nx=(h(i,l)-h(i,r))*.5f/fmaxf(.00031f,m->du);
  float ny=(h(i,d)-h(i,u))*.5f/fmaxf(.00031f,m->dv);
  nx+=m->bx*.88f+s.grain*white(3*i+1+st->seed);ny+=m->by*.88f+s.grain*white(3*i+2+st->seed);
  V bn=unit(v(nx,ny,1));
  output[i]=(Pixel){.color={byte(s.c.x),byte(s.c.y),byte(s.c.z)},.alpha=pack(s.opacity),
   .n={pack(.5f+.5f*bn.x),pack(.5f+.5f*bn.y),pack(.5f+.5f*bn.z)},
   .rough=pack(clamp(s.rough,.045f,.972f)),.metal=pack(s.metal),.ao=pack(s.ao),
   .wear=pack(s.wear),.dirt=pack(s.dirt),.snow=pack(s.snow),.wet=pack(s.wet),.rust=pack(s.rust),.coverage=255};
 }
}
// Exact squared-distance padding. First find each row's closest covered column.
// The lower envelope of cost(y) = dx^2 + (y-row)^2 yields the source row.
// This avoids diagonal drift along a straight UV edge. Coverage is never extended.
static int gutter(int pixels){
 if(!pixels)return 1;
 int *nearest_x=malloc(sizeof(int)*(size_t)N);
 int *rows=malloc(sizeof(int)*(size_t)H);
 float *boundary=malloc(sizeof(float)*(size_t)H);
 if(!nearest_x||!rows||!boundary){free(nearest_x);free(rows);free(boundary);return 0;}
 FOR(y,H){
  int start=y*W,left=-1,right=-1;
  FOR(x,W){
   if(output[start+x].coverage)left=x;
   nearest_x[start+x]=left;
  }
  for(int x=W-1;x>=0;x--){
   if(output[start+x].coverage)right=x;
   int *p=nearest_x+start+x;
   if(right>=0&&(*p<0||right-x<x-*p))*p=right;
  }
 }
 FOR(x,W){
  int last=-1;
  FOR(y,H){
   int src=nearest_x[y*W+x];if(src<0||abs(x-src)>pixels)continue;
   float crossing=-1e15f;
   while(last>=0){
    int row=rows[last],other=nearest_x[row*W+x];
    crossing=(sq(x-src)-sq(x-other))/(2.f*(y-row))+.5f*(y+row);
    if(crossing>boundary[last])break;
    last--;
   }
   last++;rows[last]=y;boundary[last]=last?crossing:-1e15f;
  }
  if(last<0)continue;
  int k=0;
  FOR(y,H){
   int loc=y*W+x;if(output[loc].coverage)continue;
   while(k<last&&boundary[k+1]<y)k++;
   int row=rows[k],u=nearest_x[row*W+x];
   if(sq(x-u)+sq(y-row)>sq(pixels))continue;
   output[loc]=output[row*W+u];output[loc].coverage=0;
  }
 }
 free(nearest_x);free(rows);free(boundary);return 1;
}
_Static_assert(sizeof(Rule)==32*4 && sizeof(Settings)==50*4,"Control ABI");
API int wtm_abi(void){return 104;}
API int wtm_shade(int width,int height,const Sample*src,const Rule*material,int numRules,const Settings*settings,int threads,int margin,Pixel*dst,const Sample*original){
 if(width<1||height<1||(int64_t)width*height>67108864||!src||!material||numRules<=0||!settings||!dst||margin<0||margin>128)return -1;
 W=width;H=height;N=W*H;
 FOR(i,N)if(src[i].owner<0||src[i].owner>numRules||
   (original&&(original[i].owner<0||original[i].owner>numRules)))return -3;
 fx=calloc(N,sizeof(Surface));if(!fx)return -2;
 // Normal and AO filters sample neighboring owners. Bake the original surface
 // first, then stamp only new region owners before doing a single padding pass.
 rules=material;map=original?original:src;unpatched=NULL;st=settings;output=dst;
 pool(N,threads,texture);pool(N,threads,encode);
 if(original&&original!=src){
  unpatched=original;map=src;
  pool(N,threads,texture);pool(N,threads,encode);
  unpatched=NULL;
 }
 free(fx);fx=NULL;
 int ok=gutter(margin);rules=NULL;map=NULL;st=NULL;output=NULL;
 return ok?0:-2;
}
