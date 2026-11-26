window.LUZ_DESIGN = {
  sources: [
    {id: 'personal', name: '我的照片', path: 'G:\\Photos', state: 'ready'},
    {id: 'family', name: '家庭相册', path: 'E:\\Family', state: 'ready'}
  ],
  albums: [
    {id:'jinan', title:'济南之行 · 泉城印象', folder:'2026.06.15.济南之行.泉城印象', date:'2026-06-15', source:'personal', parent:null},
    {id:'museum', title:'周五，逛一间美术馆', folder:'2026.06.12.周五.美术馆', date:'2026-06-12', source:'personal', parent:null},
    {id:'mountain', title:'大南山，晚霞与山风', folder:'2026.06.05.大南山.晚霞', date:'2026-06-05', source:'personal', parent:null},
    {id:'home', title:'平凡日子里的小美好', folder:'2026.06.02.在家', date:'2026-06-02', source:'family', parent:null},
    {id:'thailand', title:'春节 · 泰国之行', folder:'2025.01.27.春节.泰国之行', date:'2025-01-27', source:'personal', parent:null, kind:'collection', description:'把一路的风景，装进同一段回忆。'},
    {id:'bangkok', title:'曼谷，街头漫步', folder:'2025.01.27.曼谷', date:'2025-01-27', source:'personal', parent:'thailand'},
    {id:'chiangmai', title:'清迈，慢下来的日子', folder:'2025.01.30.清迈', date:'2025-01-30', source:'personal', parent:'thailand'},
    {id:'island', title:'海岛日落', folder:'2025.02.02.海岛日落', date:'2025-02-02', source:'personal', parent:'thailand'},
    {id:'garden', title:'荷兰花卉小镇', folder:'2025.01.08.周三.荷兰花卉小镇', date:'2025-01-08', source:'personal', parent:null},
    {id:'autumn', title:'秋日，去山里走走', folder:'2024.10.05.秋日山行', date:'2024-10-05', source:'personal', parent:null}
  ],
  dimensions: {
    1015:[900,600],1016:[900,600],1018:[800,600],1025:[600,800],
    1035:[600,800],1036:[600,900],1039:[900,600],1043:[900,600],
    1050:[900,600],1057:[900,600],1060:[600,800],1067:[600,800]
  },
  groups: [
    {album:'jinan',date:'2026-06-15',images:[1015,1057,1067,1035,1043,1018]},
    {album:'museum',date:'2026-06-12',images:[1067,1060,1016,1036]},
    {album:'mountain',date:'2026-06-05',images:[1043,1018,1036,1016,1015]},
    {album:'home',date:'2026-06-02',images:[1025,1060,1057,1035]},
    {album:'island',date:'2025-02-02',images:[1050,1043,1035,1018]},
    {album:'chiangmai',date:'2025-01-30',images:[1039,1035,1060,1016]},
    {album:'thailand',date:'2025-01-28',images:[1060,1057]},
    {album:'bangkok',date:'2025-01-27',images:[1067,1057,1060,1050]},
    {album:'garden',date:'2025-01-08',images:[1035,1039,1018],inferred:true},
    {album:'autumn',date:'2024-10-05',images:[1018,1016,1036,1043]}
  ]
};
