export const events = {
  up: '链路恢复', down: '链路断开', report: '成员报告', withdraw: '离开报告', query: '路由器查询', frame: '数据报',
};
export const behavior = {
  registered: '已登记组', 'unknown-routers': '未登记 · 仅路由器', 'unknown-flood': '未登记 · VLAN 泛洪',
  'link-local': '链路本地', 'ingress-down': '入口断开', ingress: '原入口', 'other-vlan': '其他 VLAN',
  'port-down': '出口断开', listener: '活动监听', router: '路由器端口', pruned: '无监听或路由器资格',
  'router-learned': '学习路由器端口', 'ignored-down': '断开期间忽略', 'already-waiting': '保持等待',
  learned: '建立监听', renewed: '刷新监听', waiting: '等待离开', absent: '当前无监听',
  unchanged: '链路状态未变', up: '链路已恢复', down: '链路已断开', listening: '监听中',
};
export const evidence = {
  uncovered: '无镜像覆盖', confirmed: '已观察到', 'confirmed-absent': '确认未投递',
  missing: '预计出口未见', unexpected: '观察到额外副本',
};
export const position = row => `${row.tick}.${row.seq}`;
export const planStatus = {
  covered: '已有镜像即得分', scheduled: '已排入补采窗口', budget: '增加额度后可完成',
  physical: '物理可用性不足', contention: '同刻并发超限',
};
export const outletState = {existing: '已有镜像', scheduled: '本轮补采', missing: '仍缺证据'};
export const blockerReason = {
  'port-down': '端口掉线期间不可开启', 'first-up': '恢复首刻无法预热',
  contention: '同刻并发超过两路', budget: '本轮额度不足', unscheduled: '未排入本轮',
};
