import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import router from './router'
import { setUnauthorizedHandler } from './api/client'
import { useAuthStore } from './stores/auth'
import './styles/main.css'

const app = createApp(App)
const pinia = createPinia()
app.use(pinia)
app.use(router)

// A 401 from any protected request invalidates the local session; the router
// guard then shows the login page and preserves the current location.
setUnauthorizedHandler(() => {
  const auth = useAuthStore(pinia)
  auth.clearAuth()
  const current = router.currentRoute.value
  // Ignore 401s that happen before the first route is resolved (router startup
  // or a navigation guard); the guard itself handles unauthenticated access.
  if (current.matched.length > 0 && current.name !== 'login') {
    void router.replace({
      name: 'login',
      query:
        current.fullPath && current.fullPath !== '/'
          ? { redirect: current.fullPath }
          : undefined,
    })
  }
})

app.mount('#app')
