import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import CrossModuleView from '@/views/CrossModuleView.vue'
import JointSignView from '@/views/JointSignView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/cross-module', name: 'cross-module', component: CrossModuleView },
    // 联签台账必须排在 /:moduleKey 之前，否则会被动态模块路由吃掉。
    { path: '/joint_sign', name: 'joint-sign', component: JointSignView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router