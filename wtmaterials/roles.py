"""Fixed roles and visual recipes. All variants share this table."""
# role : (Chinese name, material, feature, primary convention)
ROLES={
'H': ('车体','armor_steel','plain','主车壳、车底和与车体不可分的附属结构'),
'T': ('炮塔','cast_armor','plain','主炮塔体、炮塔座及与其不可分的附件'),
'G': ('主炮','armor_steel','plain','炮管、抽烟器、炮口和刚性炮盾，不含帆布'),
'W': ('负重轮','armor_steel','roadwheel','触地承重轮及轮芯，整轮自动加胶圈'),
'I': ('诱导轮','cast_iron','plain','无齿端轮'),
'D': ('主动轮','bare_steel','plain','带齿端轮'),
'R': ('托带轮','rubber','plain','上部小型回程轮'),
'S': ('悬挂','cast_iron','plain','摇臂、扭杆、轮轴及传动机构，轮毂一体件随轮'),
'K': ('履带','track_steel','track','行走履带、链节和备用履带板'),
'E': ('附加装甲','armor_steel','plain','独立附甲块或反应装甲包，含成套的支架'),
'P': ('金属侧板','armor_steel','skirt','金属侧裙、翼板及刚性挡泥板'),
'F': ('橡胶挡板','flap','skirt','柔性挡泥板、橡胶裙边及帘片'),
'O': ('观瞄镜片','optic','lens','潜望镜、瞄具和观察窗的透光表面'),
'L': ('前灯与照明','headlight','lens','灯泡、前大灯、探照灯与照明透镜'),
'B': ('尾灯','tail_lamp','lens','红色尾灯与后部反光片'),
'V': ('观瞄装置','armor_steel','plain','光学本体、镜筒、瞄具外壳与仪表，不含单独的镜片'),
'A': ('副武器','gunmetal','plain','机枪、枪座、同轴武器及其附属结构'),
'M': ('烟幕装置','gunmetal','plain','烟幕弹发射筒与专属支架'),
'Q': ('舱盖','armor_steel','top','舱盖、门、舱口及可动金属盖板'),
'N': ('格栅','wire_mesh','plain','金属网、散热百叶和通风格栅'),
'X': ('排气','heat_steel','exhaust','排气管、排气口及隔热罩'),
'C': ('织物','canvas','wrap','帆布、防尘套、软包和成套捆扎物'),
'Y': ('钢索','tow_cable','plain','拖曳钢缆、缆绳和线束'),
'U': ('外挂储物','armor_steel','plain','箱柜、外置油箱、油桶和弹箱'),
'J': ('自救木','timber','plain','车外携带的木材和自救木'),
'Z': ('天线','gunmetal','plain','细长天线、天线杆、旗杆和底座'),
'XG':('其他五金','armor_steel','plain','可明确辨识的工具、普通支架、把手、紧固件或非专属装置'),
'?': ('未判定','armor_steel','plain','缺少足够的几何证据，需要复核者指定材质')
}


ROLES.update({
    "TY": ("轮胎","rubber","plain","拆出的轮胎或橡胶件，不覆盖轮毂"),
    "HW": ("轮式车轮","painted_alloy","roadwheel","合并的轮胎与轮毂"),
    "GL": ("透明窗","optic","plain","独立风挡、舷窗或座舱盖"),
    "AF": ("机体蒙皮","painted_alloy","plain","金属机身与舱门"),
    "WI": ("机翼与尾翼","painted_alloy","leading","沿正向气流冲蚀的前缘"),
    "RG": ("起落架","aluminium","connector","支柱、扭力臂、收放机构"),
    "RT": ("桨叶","painted_composite","rotor","围绕旋翼中心的一体桨盘或桨叶组"),
    "RH": ("桨毂","gunmetal","connector","桨毂、连接机构"),
    "SH": ("船壳","armor_steel","plain","水线须按最低点额外指定"),
    "DK": ("甲板","grip","top","金属甲板的防滑层"),
    "SU": ("上层建筑","painted_alloy","plain","船楼、驾驶室、舱面设备"),
    "PR": ("船用螺旋桨","brass","plain","金属叶片，不含轴套"),
})
