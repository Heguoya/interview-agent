import { createSSRApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import MdContent from './components/md/MdContent.vue'
import MdInline from './components/md/MdInline.vue'

export function createApp() {
  const app = createSSRApp(App)
  const pinia = createPinia()
  app.use(pinia)
  // Register markdown render components globally so they can reference
  // themselves recursively (nested lists / blockquotes / inline emphasis)
  // without needing to declare self in usingComponents (uni-app strips that).
  app.component('MdContent', MdContent)
  app.component('MdInline', MdInline)
  return { app }
}
