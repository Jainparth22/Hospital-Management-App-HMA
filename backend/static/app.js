// app.js  (in /frontend and copied to /backend/static)
// Using module script; Vue is available as global "Vue"
const { createApp, ref, reactive, computed } = Vue;

// ==============================
//  Auth helper
// ==============================
const auth = {
  tokenKey: 'hms_token',

  setToken(t) {
    if (t) {
      localStorage.setItem(this.tokenKey, t);
    } else {
      localStorage.removeItem(this.tokenKey);
    }
  },

  getToken() {
    return localStorage.getItem(this.tokenKey);
  },

  clear() {
    localStorage.removeItem(this.tokenKey);
  },

  headers() {
    const t = this.getToken();
    return t ? { Authorization: 'Bearer ' + t } : {};
  },
};

// ==============================
//  Component imports
// ==============================
import { Admin } from './components/admin.js';
import { Doctor } from './components/doctor.js';
import { Patient } from './components/patient.js';

// ==============================
//  Landing page visibility helper
// ==============================
function setLandingVisible(show) {
  const ids = [
    'hero',
    'about',
    'specialties',
    'facilities',
    'quality',
    'diagnostics',
    'community',
    'faq-section',
  ];
  ids.forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    el.style.display = show ? '' : 'none';
  });

  // Toggle dashboard visual mode
  document.body.classList.toggle('hms-dashboard-mode', !show);
}

// ==============================
//  Navbar auth links helper
// ==============================
function updateNavbarAuthLinks() {
  const loggedIn = !!auth.getToken();

  const loginEl = document.getElementById('nav-login');
  const registerEl = document.getElementById('nav-register');
  const logoutEl = document.getElementById('nav-logout');

  // When logged in, hide login/register buttons from index navbar
  if (loginEl) loginEl.style.display = loggedIn ? 'none' : '';
  if (registerEl) registerEl.style.display = loggedIn ? 'none' : '';

  // When logged in, show logout; when logged out, hide it
  if (logoutEl) {
    logoutEl.style.display = loggedIn ? '' : 'none';

    // Bind logout once to avoid duplicate listeners
    if (!logoutEl._hmsBound) {
      logoutEl.addEventListener('click', (e) => {
        e.preventDefault();
        auth.clear();
        localStorage.removeItem('hms_role');
        window.location.reload();
      });
      logoutEl._hmsBound = true;
    }
  }
}

// Initial navbar state based on token (index.html navbar only)
// #nav-login, #nav-register, #nav-logout must exist in index.html navbar
updateNavbarAuthLinks();

// ==============================
//  Login component
// ==============================
const Login = {
  template: `
    <div class="card mx-auto" style="max-width:420px">
      <div class="card-body">
        <h5 class="card-title mb-3">Login</h5>
        <div v-if="msg" class="alert alert-danger py-2 small">{{ msg }}</div>
        <form @submit.prevent="doLogin">
          <div class="mb-2">
            <input v-model="form.identifier"
                   class="form-control"
                   placeholder="Username / Email / Phone"
                   required>
          </div>
          <div class="mb-3">
            <input v-model="form.password"
                   type="password"
                   class="form-control"
                   placeholder="Password"
                   required>
          </div>
          <button class="btn btn-primary w-100" :disabled="busy">
            {{ busy ? 'Logging in...' : 'Login' }}
          </button>
        </form>

        <div class="mt-3 text-center small text-muted">
          New here?
          <a href="#" @click.prevent="$emit('switch-auth','register')">
            Create a patient account
          </a>
        </div>
      </div>
    </div>
  `,
  setup() {
    const form = reactive({ identifier: '', password: '' });
    const msg = ref(null);
    const busy = ref(false);

    async function doLogin() {
      msg.value = null;
      busy.value = true;
      try {
        const res = await axios.post('/auth/login', {
          identifier: form.identifier,
          password: form.password,
        });

        // token + role from backend
        auth.setToken(res.data.access_token);
        const role = res.data.user?.role || 'patient';
        localStorage.setItem('hms_role', role);

        // full reload so dashboards get fresh state
        window.location.reload();
      } catch (e) {
        console.error('Login failed:', e);
        msg.value =
          e.response?.data?.msg ||
          e.response?.data?.detail ||
          'Login failed';
      } finally {
        busy.value = false;
      }
    }

    return { form, doLogin, msg, busy };
  },
};

// ==============================
//  Register component (patient self-registration)
// ==============================
const Register = {
  template: `
    <div class="card mx-auto" style="max-width:480px">
      <div class="card-body">
        <h5 class="card-title mb-3">Patient Sign Up</h5>

        <div v-if="msg" :class="['alert','py-2','small', msgTypeClass]">
          {{ msg }}
        </div>

        <form @submit.prevent="doRegister">
          <div class="mb-2">
            <label class="form-label small">Full name</label>
            <input v-model="form.full_name"
                   class="form-control"
                   placeholder="Your full name"
                   required>
          </div>
          <div class="mb-2">
            <label class="form-label small">Username</label>
            <input v-model="form.username"
                   class="form-control"
                   placeholder="Choose a username"
                   required>
          </div>
          <div class="mb-2">
            <label class="form-label small">Email</label>
            <input v-model="form.email"
                   type="email"
                   class="form-control"
                   placeholder="you@example.com"
                   required>
          </div>
          <div class="mb-2">
            <label class="form-label small">Phone</label>
            <input v-model="form.contact_number"
                   class="form-control"
                   placeholder="+91..."
                   required>
          </div>
          <div class="mb-3">
            <label class="form-label small">Password</label>
            <input v-model="form.password"
                   type="password"
                   class="form-control"
                   placeholder="Create a password"
                   required>
          </div>

          <button class="btn btn-success w-100" :disabled="busy">
            {{ busy ? 'Creating account...' : 'Sign Up' }}
          </button>
        </form>

        <div class="mt-3 text-center small text-muted">
          Already have an account?
          <a href="#" @click.prevent="$emit('switch-auth','login')">
            Back to login
          </a>
        </div>
      </div>
    </div>
  `,
  setup(_, { emit }) {
    const form = reactive({
      full_name: '',
      username: '',
      email: '',
      contact_number: '',
      password: '',
    });
    const msg = ref(null);
    const msgType = ref('info'); // 'info' | 'error' | 'success'
    const busy = ref(false);

    const msgTypeClass = computed(() => {
      if (msgType.value === 'error') return 'alert-danger';
      if (msgType.value === 'success') return 'alert-success';
      return 'alert-info';
    });

    async function doRegister() {
      msg.value = null;
      busy.value = true;
      msgType.value = 'info';
      try {
        const payload = {
          username: form.username,
          email: form.email,
          password: form.password,
          full_name: form.full_name,
          contact_number: form.contact_number,
        };

        const res = await axios.post('/auth/register', payload);
        console.log('register response', res.data);

        msgType.value = 'success';
        msg.value = 'Account created. You can now log in.';
        setTimeout(() => emit('switch-auth', 'login'), 800);
      } catch (e) {
        console.error('Register failed', e);
        msgType.value = 'error';
        msg.value =
          e.response?.data?.msg ||
          e.response?.data?.detail ||
          'Registration failed';
      } finally {
        busy.value = false;
      }
    }

    return { form, msg, msgTypeClass, busy, doRegister };
  },
};

// ==============================
//  Root Vue app
// ==============================
const root = {
  components: { Login, Register, Admin, Doctor, Patient },

  data() {
    const token = auth.getToken();
    const role = localStorage.getItem('hms_role');

    // read flag from landing page: if set, prefer register mode
    const wantRegister = localStorage.getItem('hms_want_register') === '1';
    if (wantRegister) {
      // one-shot flag
      localStorage.removeItem('hms_want_register');
    }

    // If logged in, go straight to appropriate dashboard
    if (token && role === 'admin') {
      return { currentView: 'admin', authMode: 'login' };
    }
    if (token && role === 'doctor') {
      return { currentView: 'doctor', authMode: 'login' };
    }
    if (token && role === 'patient') {
      return { currentView: 'patient', authMode: 'login' };
    }

    // otherwise show login/register card
    return {
      currentView: 'login',
      authMode: wantRegister ? 'register' : 'login',
    };
  },

  template: `
    <div>
      <!-- dashboards -->
      <component v-if="currentView !== 'login'" :is="componentName"></component>

      <!-- auth card (login/register) -->
      <div v-else>
        <Login
          v-if="authMode === 'login'"
          @switch-auth="switchAuthMode"
        />
        <Register
          v-else
          @switch-auth="switchAuthMode"
        />
      </div>
    </div>
  `,

  computed: {
    componentName() {
      if (this.currentView === 'admin') return 'Admin';
      if (this.currentView === 'doctor') return 'Doctor';
      if (this.currentView === 'patient') return 'Patient';
      return 'Login';
    },
  },

  methods: {
    switchAuthMode(next) {
      this.authMode = next === 'register' ? 'register' : 'login';
    },

    applyLandingVisibility() {
      const loggedIn = this.currentView !== 'login';
      setLandingVisible(!loggedIn);

      if (loggedIn) {
        // make it feel like a new page
        window.scrollTo({ top: 0, left: 0, behavior: 'instant' });
      } else {
        // when logging out later you can show landing again if you add logout logic
        // window.scrollTo({ top: document.getElementById('hero')?.offsetTop || 0, behavior: 'smooth' });
      }
    },
  },

  created() {
    // initial visibility based on currentView
    this.applyLandingVisibility();
  },

  watch: {
    currentView() {
      this.applyLandingVisibility();
    },
  },
};

// ==============================
//  App bootstrap
// ==============================
const app = createApp(root);

// Expose auth so components can use it via this.$auth
app.config.globalProperties.$auth = auth;

app.mount('#app');

// Also export auth so imported components can use it via import
export { auth };
