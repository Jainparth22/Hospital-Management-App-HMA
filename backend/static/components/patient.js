// frontend/components/patient.js
/* global Vue, axios, Chart */
import { auth } from '/static/app.js';

const { ref, reactive, computed, onMounted, nextTick } = Vue;

// -------- Small pure helpers --------
function toBadgeClass(status) {
  if (!status) return 'bg-secondary';
  if (status === 'booked') return 'bg-warning text-dark';
  if (status === 'completed') return 'bg-success';
  if (status === 'cancelled') return 'bg-danger';
  return 'bg-secondary';
}

function minutesToHHMM(mins) {
  const h = String(Math.floor(mins / 60)).padStart(2, '0');
  const m = String(mins % 60).padStart(2, '0');
  return `${h}:${m}`;
}

function parseHHMM(str) {
  const [h, m] = str.split(':').map(x => parseInt(x, 10));
  if (Number.isNaN(h) || Number.isNaN(m)) return null;
  return h * 60 + m;
}

function formatStatus(status) {
  if (!status) return '';
  return status.charAt(0).toUpperCase() + status.slice(1);
}

// Expand a day's slots (["09:00-11:00","14:00"]) into start-times,
// with optional minimum start minute cutoff (for "today" logic).
function buildTimesForDay(slots, stepMinutes = 30, minStartMinutes = null) {
  const out = [];
  const seen = new Set();

  for (const raw of slots || []) {
    if (typeof raw !== 'string') continue;
    const s = raw.trim();
    if (!s) continue;

    if (s.includes('-')) {
      const [startStr, endStr] = s.split('-').map(x => x.trim());
      const start = parseHHMM(startStr);
      const end = parseHHMM(endStr);
      if (start == null || end == null || end <= start) continue;

      let t = start;
      if (minStartMinutes != null && t < minStartMinutes) {
        t = Math.ceil(minStartMinutes / stepMinutes) * stepMinutes;
      }
      for (; t + stepMinutes <= end; t += stepMinutes) {
        const label = minutesToHHMM(t);
        if (!seen.has(label)) {
          seen.add(label);
          out.push(label);
        }
      }
    } else {
      const t = parseHHMM(s);
      if (t == null) continue;
      if (minStartMinutes != null && t < minStartMinutes) continue;
      const label = minutesToHHMM(t);
      if (!seen.has(label)) {
        seen.add(label);
        out.push(label);
      }
    }
  }

  return out.sort((a, b) => parseHHMM(a) - parseHHMM(b));
}

const Patient = {
  name: 'PatientDashboard',
  template: `
    <div>
      <div class="d-flex justify-content-between align-items-center mb-3">
        <h3>Patient dashboard</h3>
        <div class="d-flex align-items-center gap-2">
          <span class="text-muted small" v-if="profileLoaded">
            {{ profile.full_name || profile.username }}
          </span>
          <button class="btn btn-sm btn-outline-secondary" @click="tab='profile'">
            Profile
          </button>
        </div>
      </div>

      <div v-if="globalError" class="alert alert-danger mb-3">
        {{ globalError }}
      </div>

      <!-- Tabs -->
      <ul class="nav nav-tabs mb-3">
        <li class="nav-item">
          <button class="nav-link" :class="{active: tab==='appointments'}"
                  @click="tab='appointments'">Appointments</button>
        </li>
        <li class="nav-item">
          <button class="nav-link" :class="{active: tab==='doctors'}"
                  @click="tab='doctors'">Doctors</button>
        </li>
        <li class="nav-item">
          <button class="nav-link" :class="{active: tab==='history'}"
                  @click="tab='history'">History</button>
        </li>
        <li class="nav-item">
          <button class="nav-link" :class="{active: tab==='profile'}"
                  @click="tab='profile'">Profile & Export</button>
        </li>
      </ul>

      <!-- APPOINTMENTS TAB -->
      <div v-if="tab==='appointments'">
        <div class="d-flex justify-content-between align-items-center mb-2">
          <h5>Upcoming appointments</h5>
          <button class="btn btn-sm btn-outline-secondary" @click="loadAppointments" :disabled="apptLoading">
            {{ apptLoading ? 'Refreshing...' : 'Refresh' }}
          </button>
        </div>

        <div v-if="apptError" class="alert alert-danger mb-2">{{ apptError }}</div>

        <table class="table table-sm align-middle">
          <thead>
            <tr>
              <th>ID</th>
              <th>Date / Time</th>
              <th>Doctor</th>
              <th>Status</th>
              <th style="width: 220px;">Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="a in upcomingAppointments" :key="a.id">
              <td>{{ a.id }}</td>
              <td>{{ a.date }} {{ a.time }}</td>
              <td>Dr. {{ a.doctor_full_name || a.doctor_username }}</td>
              <td>
                <span class="badge" :class="toBadgeClass(a.status)">
                  {{ formatStatus(a.status) }}
                </span>
              </td>
              <td>
                <button class="btn btn-sm btn-outline-primary me-1"
                        @click="openReschedule(a)">
                  Reschedule
                </button>
                <button class="btn btn-sm btn-outline-danger"
                        @click="cancelAppointment(a)"
                        :disabled="cancelBusyId === a.id">
                  {{ cancelBusyId === a.id ? '...' : 'Cancel' }}
                </button>
              </td>
            </tr>
            <tr v-if="!apptLoading && !upcomingAppointments.length">
              <td colspan="5" class="text-muted small">No upcoming appointments.</td>
            </tr>
          </tbody>
        </table>

        <!-- Reschedule box -->
        <div v-if="rescheduleTarget" class="card mt-3">
          <div class="card-body">
            <div class="d-flex justify-content-between align-items-center mb-2">
              <h6 class="mb-0">
                Reschedule appointment #{{ rescheduleTarget.id }}
                ({{ rescheduleTarget.date }} {{ rescheduleTarget.time }},
                 Dr. {{ rescheduleTarget.doctor_full_name || rescheduleTarget.doctor_username }}
                )
              </h6>
              <button class="btn btn-sm btn-outline-secondary" @click="clearReschedule">Close</button>
            </div>

            <div v-if="rescheduleError" class="alert alert-danger mb-2">
              {{ rescheduleError }}
            </div>

            <div v-if="rescheduleLoading" class="text-muted small mb-2">
              Loading doctor availability...
            </div>

            <div v-else>
              <div class="row g-2 align-items-end">
                <div class="col-md-4">
                  <label class="form-label small">Date</label>
                  <select v-model="rescheduleForm.date" class="form-select">
                    <option disabled value="">Choose date</option>
                    <option v-for="d in rescheduleDates" :key="d" :value="d">{{ d }}</option>
                  </select>
                </div>
                <div class="col-md-4">
                  <label class="form-label small">Time</label>
                  <select v-model="rescheduleForm.time" class="form-select" :disabled="!rescheduleForm.date">
                    <option disabled value="">Choose time</option>
                    <option v-for="t in rescheduleTimesForSelectedDate" :key="t" :value="t">
                      {{ t }}
                    </option>
                  </select>
                </div>
                <div class="col-md-4">
                  <button class="btn btn-success w-100"
                          :disabled="!rescheduleForm.date || !rescheduleForm.time || rescheduleSaving"
                          @click="submitReschedule">
                    {{ rescheduleSaving ? 'Saving...' : 'Save new slot' }}
                  </button>
                </div>
              </div>
              <p class="text-muted small mt-2">
                Uses 30-minute slots; backend still does final conflict checks.
              </p>
            </div>
          </div>
        </div>

        <!-- Analytics: charts side by side -->
        <div class="mt-4">
          <h5>My doctor analytics</h5>
          <div class="row g-3 mt-1">
            <!-- Upcoming week chart -->
            <div class="col-md-6">
              <div class="h-100">
                <h6>Upcoming week (next 7 days)</h6>
                <div v-if="hasDoctorChartData" class="hms-chart-card mt-2">
                  <div class="hms-chart-title">Appointments by doctor</div>
                  <div class="hms-chart-wrapper">
                    <canvas id="patient-doctor-chart"></canvas>
                  </div>
                </div>
                <div v-else class="text-muted small mt-2">
                  No booked or completed appointments in the next 7 days.
                </div>
              </div>
            </div>

            <!-- All-time visits chart -->
            <div class="col-md-6">
              <div class="h-100">
                <h6>All-time visits</h6>
                <div v-if="hasTotalDoctorChartData" class="hms-chart-card mt-2">
                  <div class="hms-chart-title">All Doctors</div>
                  <div class="hms-chart-wrapper">
                    <canvas id="patient-total-doctor-chart"></canvas>
                  </div>
                </div>
                <div v-else class="text-muted small mt-2">
                  No past appointments recorded yet.
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- DOCTORS TAB -->
      <div v-if="tab==='doctors'">
        <div class="d-flex justify-content-between align-items-center mb-2">
          <h5>Find doctors</h5>
          <button class="btn btn-sm btn-outline-secondary" @click="loadDoctors" :disabled="docLoading">
            {{ docLoading ? 'Refreshing...' : 'Refresh' }}
          </button>
        </div>

        <div class="row g-2 mb-3">
          <div class="col-md-4">
            <input v-model="docSearch.q" class="form-control" placeholder="Name or specialization">
          </div>
          <div class="col-md-3">
            <input v-model="docSearch.specialization" class="form-control" placeholder="Specialization">
          </div>
          <div class="col-md-3">
            <input v-model="docSearch.date" type="date" class="form-control">
          </div>
          <div class="col-md-2">
            <button class="btn btn-primary w-100" @click="loadDoctors">Search</button>
          </div>
        </div>

        <div v-if="docError" class="alert alert-danger mb-2">{{ docError }}</div>

        <div v-if="!docLoading && !doctors.length" class="text-muted small">
          No doctors found.
        </div>

        <div class="row">
          <div v-for="d in doctors" :key="d.id" class="col-md-6 mb-3">
            <div class="card h-100">
              <div class="card-body d-flex flex-column">
                <div class="d-flex justify-content-between mb-1">
                  <h6 class="mb-0">{{ d.full_name || d.username }}</h6>
                  <span class="badge bg-info">{{ d.department_name || 'Dept #' + d.department_id }}</span>
                </div>
                <div class="text-muted small mb-1">
                  {{ d.specialization || 'No specialization specified' }}
                </div>
                <p class="small mb-2" v-if="d.bio">{{ d.bio }}</p>
                <p class="small mb-2" v-else>No bio provided.</p>

                <div class="small mb-2">
                  <strong>Availability (next 7 days):</strong>
                  <div v-if="d.availability && d.availability.length">
                    <div v-for="day in d.availability" :key="day.date">
                      <span class="fw-semibold">{{ day.date }}:</span>
                      <span class="text-muted">{{ day.slots.join(', ') }}</span>
                    </div>
                  </div>
                  <div v-else class="text-muted">No availability set.</div>
                </div>

                <div class="mt-auto d-flex justify-content-between align-items-center">
                  <button class="btn btn-sm btn-outline-primary"
                          @click="openBooking(d)">
                    Book appointment
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Booking panel -->
        <div v-if="bookingDoctor" class="card mt-3">
          <div class="card-body">
            <div class="d-flex justify-content-between align-items-center mb-2">
              <h6 class="mb-0">
                Book with Dr. {{ bookingDoctor.full_name || bookingDoctor.username }}
              </h6>
              <button class="btn btn-sm btn-outline-secondary" @click="clearBooking">Close</button>
            </div>

            <div v-if="bookingError" class="alert alert-danger mb-2">{{ bookingError }}</div>

            <div v-if="bookingLoading" class="text-muted small mb-2">
              Loading doctor's availability...
            </div>

            <div v-else>
              <div class="row g-2 align-items-end">
                <div class="col-md-4">
                  <label class="form-label small">Date</label>
                  <select v-model="bookingForm.date" class="form-select">
                    <option disabled value="">Choose date</option>
                    <option v-for="d in bookingDates" :key="d" :value="d">
                      {{ d }}
                    </option>
                  </select>
                </div>
                <div class="col-md-4">
                  <label class="form-label small">Time</label>
                  <select v-model="bookingForm.time" class="form-select" :disabled="!bookingForm.date">
                    <option disabled value="">Choose time</option>
                    <option v-for="t in bookingTimesForSelectedDate" :key="t" :value="t">
                      {{ t }}
                    </option>
                  </select>
                </div>
                <div class="col-md-4">
                  <button class="btn btn-success w-100"
                          :disabled="!bookingForm.date || !bookingForm.time || bookingSaving"
                          @click="openPaymentModal">
                    Proceed to payment
                  </button>
                </div>
              </div>
              <p class="text-muted small mt-2">
                Uses 30-minute slots; backend will still reject conflicts or invalid times.
              </p>
            </div>
          </div>
        </div>
      </div>

      <!-- HISTORY TAB -->
      <div v-if="tab==='history'">
        <div class="d-flex justify-content-between align-items-center mb-2">
          <h5>Treatment history</h5>
          <button class="btn btn-sm btn-outline-secondary" @click="loadHistory" :disabled="historyLoading">
            {{ historyLoading ? 'Refreshing...' : 'Refresh' }}
          </button>
        </div>

        <div v-if="historyError" class="alert alert-danger mb-2">{{ historyError }}</div>

        <div v-if="!historyLoading && !history.length" class="text-muted small">
          No history found yet.
        </div>

        <div class="list-group">
          <div v-for="h in history" :key="h.id" class="list-group-item">
            <div class="d-flex justify-content-between">
              <div>
                <strong>{{ h.date }} {{ h.time }}</strong>
                <span class="ms-1">– Dr. {{ h.doctor_full_name || h.doctor_username }}</span>
              </div>
              <span class="badge" :class="toBadgeClass(h.status)">
                  {{ formatStatus(h.status) }}
              </span>
            </div>
            <div v-if="h.treatment && (h.treatment.diagnosis || h.treatment.prescription || h.treatment.notes)"
                 class="mt-2 small">
              <div v-if="h.treatment.diagnosis"><strong>Diagnosis:</strong> {{ h.treatment.diagnosis }}</div>
              <div v-if="h.treatment.prescription"><strong>Rx:</strong> {{ h.treatment.prescription }}</div>
              <div v-if="h.treatment.notes"><strong>Notes:</strong> {{ h.treatment.notes }}</div>
              <div v-if="h.treatment.next_visit_suggested">
                <strong>Next visit:</strong> {{ h.treatment.next_visit_suggested }}
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- PROFILE & EXPORT TAB -->
      <div v-if="tab==='profile'">
        <div class="row">
          <div class="col-md-6 mb-3">
            <h5>Profile</h5>

            <div v-if="profileError" class="alert alert-danger mb-2">
              {{ profileError }}
            </div>
            <div v-if="profileMessage" class="alert alert-success mb-2">
              {{ profileMessage }}
            </div>

            <div v-if="!profileLoaded" class="text-muted small">
              Loading profile...
            </div>

            <form v-else @submit.prevent="saveProfile">
              <div class="mb-2">
                <label class="form-label small">Username</label>
                <input v-model="profileForm.username" class="form-control">
              </div>
              <div class="mb-2">
                <label class="form-label small">Email</label>
                <input v-model="profileForm.email" type="email" class="form-control">
              </div>
              <div class="mb-2">
                <label class="form-label small">New password</label>
                <input v-model="profileForm.password" type="password" class="form-control">
                <div class="form-text">Leave blank to keep current password.</div>
              </div>
              <div class="mb-2">
                <label class="form-label small">Full name</label>
                <input v-model="profileForm.full_name" class="form-control">
              </div>
              <div class="mb-3">
                <label class="form-label small">Contact number</label>
                <input v-model="profileForm.contact_number" class="form-control">
              </div>
              <button class="btn btn-primary" :disabled="profileSaving">
                {{ profileSaving ? 'Saving...' : 'Save changes' }}
              </button>
            </form>
          </div>

          <div class="col-md-6 mb-3">
            <h5>Export treatments (CSV)</h5>

            <div v-if="exportError" class="alert alert-danger mb-2">{{ exportError }}</div>
            <div v-if="exportMessage" class="alert alert-info mb-2">{{ exportMessage }}</div>

            <p class="small">
              This uses the async Celery job:
              it generates a CSV with all your appointments and treatments,
              then you can download it when ready.
            </p>

            <div class="mb-2">
              <button class="btn btn-outline-primary me-2"
                      @click="startExport"
                      :disabled="exportStarting">
                {{ exportStarting ? 'Starting...' : 'Start CSV export' }}
              </button>

              <button class="btn btn-outline-secondary me-2"
                      @click="checkExportStatus"
                      :disabled="!exportTaskId || exportChecking">
                {{ exportChecking ? 'Checking...' : 'Check status' }}
              </button>

              <button class="btn btn-success"
                      v-if="exportReady"
                      @click="downloadExport">
                Download CSV
              </button>
            </div>

            <div class="small">
              <div><strong>Task ID:</strong> <span class="text-monospace">{{ exportTaskId || '—' }}</span></div>
              <div><strong>State:</strong> {{ exportState || '—' }}</div>
            </div>
          </div>
        </div>
      </div>

      <!-- Payment gateway (dummy, Flipkart-style) -->
      <div v-if="showPaymentModal" class="hms-payment-overlay">
        <div class="hms-payment-modal">
          <div class="hms-payment-header">
            <div>
              <h6 class="mb-0">Payment gateway (dummy)</h6>
              <small class="text-muted">
                This is a simulated payment screen for the MAD-II project. No real money is involved.
              </small>
            </div>
            <button class="btn btn-sm btn-outline-light" @click="closePaymentModal">Close</button>
          </div>

          <div class="hms-payment-body">
            <!-- LEFT: methods -->
            <div class="hms-payment-methods">
              <p class="small text-muted mb-2">Saved payment options</p>
              <button
                type="button"
                class="hms-payment-method-btn"
                :class="{ active: paymentMethod === 'upi' }"
                @click="paymentMethod = 'upi'"
              >
                UPI
                <div class="small text-muted mb-0">Pay by any UPI app (dummy)</div>
              </button>

              <button
                type="button"
                class="hms-payment-method-btn"
                :class="{ active: paymentMethod === 'card' }"
                @click="paymentMethod = 'card'"
              >
                Credit / Debit card
                <div class="small text-muted mb-0">Visa / Mastercard / RuPay (dummy)</div>
              </button>
            </div>

            <!-- RIGHT: summary + form -->
            <div class="hms-payment-right">
              <div class="hms-payment-summary">
                <div class="hms-payment-summary-row">
                  <span class="hms-payment-summary-label">Doctor</span>
                  <span class="hms-payment-summary-value">
                    {{ bookingDoctor?.full_name || bookingDoctor?.username || '—' }}
                  </span>
                </div>
                <div class="hms-payment-summary-row">
                  <span class="hms-payment-summary-label">Date</span>
                  <span class="hms-payment-summary-value">{{ bookingForm.date || '—' }}</span>
                </div>
                <div class="hms-payment-summary-row">
                  <span class="hms-payment-summary-label">Time</span>
                  <span class="hms-payment-summary-value">{{ bookingForm.time || '—' }}</span>
                </div>
                <div class="hms-payment-summary-row">
                  <span class="hms-payment-summary-label">Amount</span>
                  <span class="hms-payment-summary-value">₹500 (dummy)</span>
                </div>
              </div>

              <div class="hms-payment-form">
                <!-- UPI FORM -->
                <div v-if="paymentMethod === 'upi'">
                  <label class="form-label">Enter UPI ID</label>
                  <input
                    v-model="paymentForm.upiId"
                    class="form-control mb-2"
                    placeholder="yourname@upi"
                  >
                  <small class="text-muted">
                    This is a dummy field – no real UPI request will be sent.
                  </small>
                </div>

                <!-- CARD FORM -->
                <div v-else>
                  <div class="mb-2">
                    <label class="form-label">Card number</label>
                    <input
                      v-model="paymentForm.cardNumber"
                      class="form-control"
                      placeholder="4111 1111 1111 1111"
                    >
                  </div>
                  <div class="row g-2 mb-1">
                    <div class="col-6">
                      <label class="form-label">Expiry</label>
                      <input
                        v-model="paymentForm.expiry"
                        class="form-control"
                        placeholder="12/29"
                      >
                    </div>
                    <div class="col-6">
                      <label class="form-label">CVV</label>
                      <input
                        v-model="paymentForm.cvv"
                        class="form-control"
                        placeholder="123"
                        type="password"
                      >
                    </div>
                  </div>
                  <small class="text-muted">
                    These details are not sent to any payment gateway – they are stored only in memory for this demo.
                  </small>
                </div>
              </div>
            </div>
          </div>

          <div class="hms-payment-footer">
            <button
              class="btn btn-success"
              :disabled="bookingSaving"
              @click="payAndConfirm"
            >
              {{ bookingSaving ? 'Processing...' : 'Pay now & confirm appointment' }}
            </button>
          </div>
        </div>
      </div>
    </div>
  `,
  setup() {
    // -------- High-level UI state --------
    const tab = ref('appointments');
    const globalError = ref(null);

    // -------- Profile state --------
    const profile = reactive({
      id: null,
      username: '',
      email: '',
      full_name: '',
      contact_number: '',
    });
    const profileForm = reactive({
      full_name: '',
      contact_number: '',
      username: '',
      email: '',
      password: '',
    });
    const profileLoaded = ref(false);
    const profileSaving = ref(false);
    const profileError = ref(null);
    const profileMessage = ref(null);

    // -------- Appointments list state --------
    const appointments = ref([]);
    const apptLoading = ref(false);
    const apptError = ref(null);
    const cancelBusyId = ref(null);

    // -------- Reschedule state --------
    const rescheduleTarget = ref(null);
    const rescheduleAv = ref([]); // availability list
    const rescheduleForm = reactive({ date: '', time: '' });
    const rescheduleLoading = ref(false);
    const rescheduleSaving = ref(false);
    const rescheduleError = ref(null);

    const rescheduleDates = computed(() =>
      rescheduleAv.value.map(d => d.date)
    );
    const rescheduleTimesForSelectedDate = computed(() => {
      const d = rescheduleForm.date;
      if (!d) return [];
      const entry = rescheduleAv.value.find(x => x.date === d);
      if (!entry) return [];

      let min = null;
      const todayStr = new Date().toISOString().slice(0, 10);
      if (d === todayStr) {
        const now = new Date();
        min = now.getHours() * 60 + now.getMinutes();
        // could add padding if needed
      }

      return buildTimesForDay(entry.slots, 30, min);
    });

    const upcomingAppointments = computed(() => {
      const now = new Date();

      return appointments.value
        .filter(a => {
          if (a.status !== 'booked') return false;
          const dt = new Date(a.date + 'T' + a.time + ':00');
          return dt >= now; // only future ones
        })
        .sort((a, b) => {
          const da = new Date(a.date + 'T' + a.time + ':00');
          const db = new Date(b.date + 'T' + b.time + ':00');
          return da - db;
        });
    });

    // -------- Doctors search state --------
    const docSearch = reactive({
      q: '',
      specialization: '',
      date: ''
    });
    const doctors = ref([]);
    const docLoading = ref(false);
    const docError = ref(null);

    // -------- Booking state (doctor + slot) --------
    const bookingDoctor = ref(null);
    const bookingAv = ref([]);
    const bookingForm = reactive({ date: '', time: '' });
    const bookingLoading = ref(false);
    const bookingSaving = ref(false);
    const bookingError = ref(null);

    const bookingDates = computed(() =>
      bookingAv.value.map(d => d.date)
    );
    const bookingTimesForSelectedDate = computed(() => {
      const d = bookingForm.date;
      if (!d) return [];
      const entry = bookingAv.value.find(x => x.date === d);
      if (!entry) return [];

      let min = null;
      const todayStr = new Date().toISOString().slice(0, 10);
      if (d === todayStr) {
        const now = new Date();
        min = now.getHours() * 60 + now.getMinutes();
      }

      return buildTimesForDay(entry.slots, 30, min);
    });

    // -------- Payment state (dummy gateway) --------
    const showPaymentModal = ref(false);
    const paymentMethod = ref('card'); // 'card' | 'upi'
    const paymentForm = reactive({
      cardNumber: '',
      expiry: '',
      cvv: '',
      upiId: '',
    });

    // -------- History state --------
    const history = ref([]);
    const historyLoading = ref(false);
    const historyError = ref(null);

    // -------- Export CSV state --------
    const exportTaskId = ref(null);
    const exportState = ref(null);
    const exportReady = ref(false);
    const exportError = ref(null);
    const exportMessage = ref(null);
    const exportStarting = ref(false);
    const exportChecking = ref(false);

    // -------- Charts: upcoming week & all-time visits --------
    const patientDoctorLabels = ref([]);
    const patientDoctorCounts = ref([]);
    let patientDoctorChart = null;

    const hasDoctorChartData = computed(
      () => patientDoctorLabels.value.length > 0
    );

    const patientTotalDoctorLabels = ref([]);
    const patientTotalDoctorCounts = ref([]);
    let patientTotalDoctorChart = null;

    const hasTotalDoctorChartData = computed(
      () => patientTotalDoctorLabels.value.length > 0
    );

    function computePatientDoctorChartData() {
      // today..today+7 window (local time)
      const today = new Date();
      today.setHours(0, 0, 0, 0);
      const max = new Date(today);
      max.setDate(max.getDate() + 7);

      const counts = new Map();

      for (const a of appointments.value) {
        if (a.status !== 'booked' && a.status !== 'completed') continue;
        if (!a.date || !a.time) continue;

        const dt = new Date(`${a.date}T${a.time}:00`);
        if (Number.isNaN(dt.getTime())) continue;
        if (dt < today || dt > max) continue;

        const label =
          a.doctor_full_name ||
          a.doctor_username ||
          (a.doctor_id != null ? `Doctor #${a.doctor_id}` : 'Unknown doctor');

        counts.set(label, (counts.get(label) || 0) + 1);
      }

      patientDoctorLabels.value = Array.from(counts.keys());
      patientDoctorCounts.value = Array.from(counts.values());
    }

    function renderPatientDoctorChart() {
      const canvas = document.getElementById('patient-doctor-chart');
      if (
        !canvas ||
        !patientDoctorLabels.value.length ||
        typeof Chart === 'undefined'
      ) {
        return;
      }

      const ctx = canvas.getContext('2d');
      if (!ctx) return;

      if (patientDoctorChart) {
        patientDoctorChart.destroy();
      }

      // simple repeating palette
      const baseColors = [
        'rgba(59,130,246,0.9)',   // blue
        'rgba(239,68,68,0.9)',    // red
        'rgba(16,185,129,0.9)',   // emerald
        'rgba(234,179,8,0.9)',    // amber
        'rgba(168,85,247,0.9)',   // purple
        'rgba(249,115,22,0.9)'    // orange
      ];
      const bg = [];
      const border = [];
      for (let i = 0; i < patientDoctorLabels.value.length; i++) {
        const c = baseColors[i % baseColors.length];
        bg.push(c);
        border.push(c.replace('0.9', '1'));
      }

      patientDoctorChart = new Chart(ctx, {
        type: 'doughnut',
        data: {
          labels: patientDoctorLabels.value,
          datasets: [
            {
              data: patientDoctorCounts.value,
              backgroundColor: bg,
              borderColor: border,
              borderWidth: 2,
              hoverOffset: 6,
              cutout: '65%'
            }
          ]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: {
              position: 'bottom',
              labels: {
                color: '#d1d5db',
                boxWidth: 14,
                boxHeight: 14,
                padding: 16
              }
            },
            tooltip: {
              backgroundColor: 'rgba(15,23,42,0.95)',
              borderColor: 'rgba(148,163,184,0.6)',
              borderWidth: 1,
              titleColor: '#e5e7eb',
              bodyColor: '#e5e7eb'
            }
          }
        }
      });
    }

    function computePatientTotalDoctorChartData() {
      const counts = new Map();

      for (const h of history.value || []) {
        const label =
          h.doctor_full_name ||
          h.doctor_username ||
          (h.doctor_id != null ? `Doctor #${h.doctor_id}` : 'Unknown doctor');

        counts.set(label, (counts.get(label) || 0) + 1);
      }

      patientTotalDoctorLabels.value = Array.from(counts.keys());
      patientTotalDoctorCounts.value = Array.from(counts.values());
    }

    function renderPatientTotalDoctorChart() {
      const canvas = document.getElementById('patient-total-doctor-chart');
      if (
        !canvas ||
        !patientTotalDoctorLabels.value.length ||
        typeof Chart === 'undefined'
      ) {
        return;
      }

      const ctx = canvas.getContext('2d');
      if (!ctx) return;

      if (patientTotalDoctorChart) {
        patientTotalDoctorChart.destroy();
      }

      const baseColors = [
        'rgba(59,130,246,0.9)',   // blue
        'rgba(239,68,68,0.9)',    // red
        'rgba(16,185,129,0.9)',   // emerald
        'rgba(234,179,8,0.9)',    // amber
        'rgba(168,85,247,0.9)',   // purple
        'rgba(249,115,22,0.9)'    // orange
      ];
      const bg = [];
      const border = [];
      for (let i = 0; i < patientTotalDoctorLabels.value.length; i++) {
        const c = baseColors[i % baseColors.length];
        bg.push(c);
        border.push(c.replace('0.9', '1'));
      }

      patientTotalDoctorChart = new Chart(ctx, {
        type: 'doughnut',
        data: {
          labels: patientTotalDoctorLabels.value,
          datasets: [
            {
              data: patientTotalDoctorCounts.value,
              backgroundColor: bg,
              borderColor: border,
              borderWidth: 2,
              hoverOffset: 6,
              cutout: '65%'
            }
          ]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: {
              position: 'bottom',
              labels: {
                color: '#d1d5db',
                boxWidth: 14,
                boxHeight: 14,
                padding: 16
              }
            },
            tooltip: {
              backgroundColor: 'rgba(15,23,42,0.95)',
              borderColor: 'rgba(148,163,184,0.6)',
              borderWidth: 1,
              titleColor: '#e5e7eb',
              bodyColor: '#e5e7eb'
            }
          }
        }
      });
    }

    // -------- API helpers --------
    function headers() {
      if (!auth || !auth.headers) {
        console.error('auth helper missing');
        return {};
      }
      return auth.headers();
    }

    // -------- Profile API --------
    async function loadProfile() {
      profileError.value = null;
      profileMessage.value = null;
      try {
        const r = await axios.get('/patient/profile', { headers: headers() });
        const d = r.data;
        profile.id = d.id;
        profile.username = d.username;
        profile.email = d.email;
        profile.full_name = d.full_name;
        profile.contact_number = d.contact_number;

        profileForm.full_name = d.full_name || '';
        profileForm.contact_number = d.contact_number || '';
        profileForm.username = d.username || '';
        profileForm.email = d.email || '';
        profileForm.password = '';
        profileLoaded.value = true;
      } catch (e) {
        console.error('loadProfile failed', e);
        profileError.value = e.response?.data?.msg || e.message || 'Failed to load profile';
      }
    }

    async function saveProfile() {
      profileSaving.value = true;
      profileError.value = null;
      profileMessage.value = null;
      try {
        const body = {
          full_name: profileForm.full_name,
          contact_number: profileForm.contact_number,
          username: profileForm.username,
          email: profileForm.email,
          password: profileForm.password || null
        };

        await axios.put('/patient/profile', body, { headers: headers() });

        profile.full_name = profileForm.full_name;
        profile.contact_number = profileForm.contact_number;
        profile.username = profileForm.username;
        profile.email = profileForm.email;

        profileMessage.value = 'Profile updated.';
        profileForm.password = '';
      } catch (e) {
        console.error('saveProfile failed', e);
        profileError.value = e.response?.data?.msg || e.message || 'Failed to update profile';
      } finally {
        profileSaving.value = false;
      }
    }

    // -------- Appointments API --------
    async function loadAppointments() {
      apptLoading.value = true;
      apptError.value = null;
      try {
        const r = await axios.get('/patient/appointments', { headers: headers() });
        appointments.value = r.data.appointments || [];

        // recompute + render patient doctor chart
        computePatientDoctorChartData();
        await nextTick();
        renderPatientDoctorChart();
      } catch (e) {
        console.error('loadAppointments failed', e);
        apptError.value = e.response?.data?.msg || e.message || 'Failed to load appointments';
      } finally {
        apptLoading.value = false;
      }
    }

    async function cancelAppointment(a) {
      const ok = confirm(`Cancel appointment #${a.id} on ${a.date} ${a.time}?`);
      if (!ok) return;

      cancelBusyId.value = a.id;
      try {
        await axios.put(`/patient/appointments/${a.id}/cancel`, {}, { headers: headers() });
        await loadAppointments();
      } catch (e) {
        console.error('cancelAppointment failed', e);
        alert(e.response?.data?.msg || e.message || 'Failed to cancel appointment');
      } finally {
        cancelBusyId.value = null;
      }
    }

    // -------- Reschedule API --------
    function clearReschedule() {
      rescheduleTarget.value = null;
      rescheduleAv.value = [];
      rescheduleForm.date = '';
      rescheduleForm.time = '';
      rescheduleError.value = null;
      rescheduleLoading.value = false;
      rescheduleSaving.value = false;
    }

    async function openReschedule(a) {
      rescheduleTarget.value = a;
      rescheduleError.value = null;
      rescheduleLoading.value = true;
      rescheduleForm.date = '';
      rescheduleForm.time = '';
      rescheduleAv.value = [];
      try {
        const r = await axios.get(`/patient/doctors/${a.doctor_id}/availability`, { headers: headers() });
        rescheduleAv.value = r.data.availability || [];
      } catch (e) {
        console.error('openReschedule failed', e);
        rescheduleError.value = e.response?.data?.msg || e.message || 'Failed to load availability';
      } finally {
        rescheduleLoading.value = false;
      }
    }

    async function submitReschedule() {
      if (!rescheduleTarget.value) return;
      if (!rescheduleForm.date || !rescheduleForm.time) {
        rescheduleError.value = 'Choose date and time.';
        return;
      }
      rescheduleSaving.value = true;
      rescheduleError.value = null;
      try {
        const id = rescheduleTarget.value.id;
        const body = {
          date: rescheduleForm.date,
          time: rescheduleForm.time,
        };
        const r = await axios.put(`/patient/appointments/${id}/reschedule`, body, {
          headers: headers()
        });
        await loadAppointments();
        clearReschedule();
        console.log('Reschedule ok', r.data);
      } catch (e) {
        console.error('submitReschedule failed', e);
        rescheduleError.value = e.response?.data?.msg || e.message || 'Failed to reschedule';
      } finally {
        rescheduleSaving.value = false;
      }
    }

    // -------- Doctors search API --------
    async function loadDoctors() {
      docLoading.value = true;
      docError.value = null;
      try {
        const params = {};
        if (docSearch.q) params.q = docSearch.q;
        if (docSearch.specialization) params.specialization = docSearch.specialization;
        if (docSearch.date) params.date = docSearch.date;

        const r = await axios.get('/patient/doctors', {
          headers: headers(),
          params
        });
        doctors.value = (r.data.doctors || []).map(d => ({
          ...d,
          department_name: d.department_name || null
        }));
      } catch (e) {
        console.error('loadDoctors failed', e);
        docError.value = e.response?.data?.msg || e.message || 'Failed to load doctors';
      } finally {
        docLoading.value = false;
      }
    }

    // -------- Booking flow (before payment) --------
    function clearBooking() {
      bookingDoctor.value = null;
      bookingAv.value = [];
      bookingForm.date = '';
      bookingForm.time = '';
      bookingLoading.value = false;
      bookingSaving.value = false;
      bookingError.value = null;
    }

    async function openBooking(d) {
      bookingDoctor.value = d;
      bookingLoading.value = true;
      bookingError.value = null;
      bookingForm.date = '';
      bookingForm.time = '';
      bookingAv.value = [];
      try {
        const r = await axios.get(`/patient/doctors/${d.id}/availability`, { headers: headers() });
        bookingAv.value = r.data.availability || [];
      } catch (e) {
        console.error('openBooking failed', e);
        bookingError.value = e.response?.data?.msg || e.message || 'Failed to load availability';
      } finally {
        bookingLoading.value = false;
      }
    }

    async function submitBooking() {
    if (!bookingDoctor.value) {
      throw new Error('No doctor selected');
    }
    if (!bookingForm.date || !bookingForm.time) {
      const err = new Error('Choose date and time.');
      bookingError.value = err.message;
      throw err;
    }

    bookingSaving.value = true;
    bookingError.value = null;

    try {
      const body = {
        doctor_id: bookingDoctor.value.id,
        date: bookingForm.date,
        time: bookingForm.time,
      };

      const r = await axios.post('/patient/appointments/book', body, {
        headers: headers()
      });
      // Record the (simulated) payment. The server decides the amount.
      try {
        await axios.post(`/patient/appointments/${r.data.appointment.id}/pay`,
          { method: paymentMethod.value }, { headers: headers() });
      } catch (payError) {
        alert('Appointment booked, but the payment was not recorded.');
      }

      await loadAppointments();
      clearBooking(); // only on success
    } catch (e) {
      console.error('submitBooking failed', e);
      // show backend message (e.g. "slot conflicts with existing appointment for doctor")
      bookingError.value =
        e.response?.data?.msg || e.message || 'Failed to book appointment';
      // IMPORTANT: rethrow so payAndConfirm knows it failed
      throw e;
    } finally {
      bookingSaving.value = false;
    }
  }
    // Check if the selected doctor/date/time conflicts with an existing booked appointment
    function hasBookingConflict() {
      if (!bookingDoctor.value || !bookingForm.date || !bookingForm.time) return false;

      return appointments.value.some(a =>
        a.status === 'booked' &&
        a.doctor_id === bookingDoctor.value.id &&
        a.date === bookingForm.date &&
        a.time === bookingForm.time
      );
    }
    // -------- Payment modal logic (dummy) --------
    async function openPaymentModal() {
      bookingError.value = null;

      if (!bookingDoctor.value) {
        bookingError.value = 'Choose a doctor first.';
        return;
      }
      if (!bookingForm.date || !bookingForm.time) {
        bookingError.value = 'Choose date and time.';
        return;
      }

      // 1) Optional: quick self-conflict check using current patient's appointments
      if (hasBookingConflict()) {
        bookingError.value = 'This slot conflicts with an existing appointment for this doctor.';
        return;
      }

      // 2) Server-side validation: checks conflicts with ALL patients
      try {
        const body = {
          doctor_id: bookingDoctor.value.id,
          date: bookingForm.date,
          time: bookingForm.time,
          // duration if you ever support custom durations; otherwise default is fine
        };

        await axios.post('/patient/appointments/validate', body, {
          headers: headers(),
        });
      } catch (e) {
        console.error('openPaymentModal validate failed', e);
        bookingError.value =
          e.response?.data?.msg ||
          e.message ||
          'This slot is no longer available.';
        // IMPORTANT: do NOT open the payment modal when validation fails
        return;
      }

      // 3) Only if everything is OK, open the payment modal
      paymentMethod.value = 'card';
      paymentForm.cardNumber = '4111 1111 1111 1111';
      paymentForm.expiry = '12/29';
      paymentForm.cvv = '123';
      paymentForm.upiId = '';

      showPaymentModal.value = true;
    }

    function closePaymentModal() {
      showPaymentModal.value = false;
    }

    // Wrapper around submitBooking(): fake "payment" + actual booking
    async function payAndConfirm() {
    if (!bookingDoctor.value) return;
    if (!bookingForm.date || !bookingForm.time) return;

    bookingSaving.value = true;
    bookingError.value = null;

    try {
      await submitBooking();            // throws on conflict

      // only if the booking actually succeeded
      showPaymentModal.value = false;
      tab.value = 'appointments';
    } catch (e) {
      console.error('payAndConfirm failed', e);
      // bookingError already set by submitBooking
      // don't close modal, don't change tab
    } finally {
      bookingSaving.value = false;
    }
  }
      // -------- History API --------
    async function loadHistory() {
      historyLoading.value = true;
      historyError.value = null;
      try {
        const r = await axios.get('/patient/appointments/history', { headers: headers() });
        history.value = r.data.history || [];

        // Recompute + render total visits chart
        computePatientTotalDoctorChartData();
        await nextTick();
        renderPatientTotalDoctorChart();
      } catch (e) {
        console.error('loadHistory failed', e);
        historyError.value = e.response?.data?.msg || e.message || 'Failed to load history';
      } finally {
        historyLoading.value = false;
      }
    }

    // -------- Export CSV API --------
    async function startExport() {
      exportError.value = null;
      exportMessage.value = null;
      exportReady.value = false;
      exportStarting.value = true;
      try {
        const r = await axios.post('/patient/export/treatments/csv/async', {}, {
          headers: headers()
        });
        exportTaskId.value = r.data.task_id;
        exportState.value = 'PENDING';
        exportMessage.value = 'Export task started. Use "Check status" and then download when ready.';
      } catch (e) {
        console.error('startExport failed', e);
        exportError.value = e.response?.data?.msg || e.message || 'Failed to start export';
      } finally {
        exportStarting.value = false;
      }
    }

    async function checkExportStatus() {
      if (!exportTaskId.value) return;
      exportChecking.value = true;
      exportError.value = null;
      try {
        const r = await axios.get(`/patient/export/treatments/status/${exportTaskId.value}`, {
          headers: headers()
        });
        exportState.value = r.data.state;
        const result = r.data.result;
        if (r.data.state === 'SUCCESS' && result && result.status === 'SUCCESS') {
          exportReady.value = true;
          exportMessage.value = 'Export ready. Click "Download CSV".';
        } else if (r.data.state === 'FAILURE') {
          exportReady.value = false;
          exportError.value = 'Export failed. Check server logs.';
        }
      } catch (e) {
        console.error('checkExportStatus failed', e);
        exportError.value = e.response?.data?.msg || e.message || 'Failed to check status';
      } finally {
        exportChecking.value = false;
      }
    }

    async function downloadExport() {
      if (!exportTaskId.value) return;
      try {
        const r = await axios.get(`/patient/export/treatments/download/${exportTaskId.value}`, {
          headers: headers(),
          responseType: 'blob'
        });
        const blob = new Blob([r.data], { type: 'text/csv' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');

        let filename = 'treatments.csv';
        const dispo = r.headers['content-disposition'] || r.headers['Content-Disposition'];
        if (dispo) {
          const m = dispo.match(/filename="?([^"]+)"?/);
          if (m && m[1]) filename = m[1];
        }

        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
      } catch (e) {
        console.error('downloadExport failed', e);
        exportError.value = e.response?.data?.msg || e.message || 'Failed to download CSV';
      }
    }

    // -------- Auth / logout --------
    function logout() {
      if (auth && auth.clear) auth.clear();
      localStorage.removeItem('hms_role');
      window.location.reload();
    }

    // -------- Initial load --------
    onMounted(() => {
      loadProfile();
      loadAppointments();
      loadDoctors();
      loadHistory();
    });

    // -------- Expose to template --------
    return {
      tab,
      globalError,

      // profile
      profile,
      profileForm,
      profileLoaded,
      profileSaving,
      profileError,
      profileMessage,

      // appointments
      appointments,
      apptLoading,
      apptError,
      upcomingAppointments,
      cancelBusyId,

      // reschedule
      rescheduleTarget,
      rescheduleForm,
      rescheduleDates,
      rescheduleTimesForSelectedDate,
      rescheduleLoading,
      rescheduleSaving,
      rescheduleError,

      // doctors
      docSearch,
      doctors,
      docLoading,
      docError,

      // booking
      bookingDoctor,
      bookingForm,
      bookingDates,
      bookingTimesForSelectedDate,
      bookingLoading,
      bookingSaving,
      bookingError,

      // payment modal
      showPaymentModal,
      paymentMethod,
      paymentForm,
      openPaymentModal,
      closePaymentModal,
      payAndConfirm,

      // history
      history,
      historyLoading,
      historyError,

      // export
      exportTaskId,
      exportState,
      exportReady,
      exportError,
      exportMessage,
      exportStarting,
      exportChecking,

      // charts
      hasDoctorChartData,
      hasTotalDoctorChartData,

      // methods
      loadAppointments,
      cancelAppointment,
      openReschedule,
      clearReschedule,
      submitReschedule,

      loadDoctors,
      openBooking,
      clearBooking,
      submitBooking,

      loadHistory,

      loadProfile,
      saveProfile,

      startExport,
      checkExportStatus,
      downloadExport,

      logout,
      toBadgeClass,
      formatStatus,
    };
  }
};

export default Patient;
export { Patient };
