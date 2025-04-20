// backend/static/components/doctor.js
import { auth } from '/static/app.js';

const { ref, reactive, onMounted, computed, nextTick } = Vue;

// ======================= Doctor Dashboard Component =======================
const Doctor = {
  template: `
    <div>
      <!-- HEADER WITH NAME AS PROFILE BUTTON -->
      <div class="d-flex justify-content-between align-items-center mb-3">
        <div>
          <h3 class="mb-0">Doctor dashboard</h3>
        </div>
        <div>
          <button
            v-if="displayName"
            class="btn btn-sm btn-outline-secondary me-2"
            @click="showProfile = !showProfile"
          >
            {{ displayName }}
          </button>
        </div>
      </div>

      <!-- PROFILE PANEL -->
      <div v-if="showProfile" class="card mb-3">
        <div class="card-body small">
          <h6 class="card-title">My profile</h6>

          <div v-if="profileMsg" class="alert alert-info py-1">{{ profileMsg }}</div>

          <!-- BASIC PROFILE FORM -->
          <form @submit.prevent="saveDoctorProfile">
            <div class="row g-2">
              <div class="col-md-4">
                <label class="form-label small">Username</label>
                <input v-model="profile.username" class="form-control">
              </div>
              <div class="col-md-4">
                <label class="form-label small">Email</label>
                <input v-model="profile.email" type="email" class="form-control">
              </div>
              <div class="row g-2 mt-1">
              <div class="col-md-4">
                <label class="form-label small">Full name</label>
                <input v-model="profile.full_name" class="form-control">
              </div>
              <div class="col-md-4">
                <label class="form-label small">Department</label>
                <select v-model="profile.department_id" class="form-select">
                  <option value="">-- Select department --</option>
                  <option v-for="d in departments" :key="d.id" :value="String(d.id)">
                    {{ d.name }} (ID {{ d.id }})
                  </option>
                </select>
              </div>
            </div>

            <div class="mt-2">
              <label class="form-label small">Bio</label>
              <textarea v-model="profile.bio" rows="2" class="form-control"></textarea>
            </div>

            <button class="btn btn-sm btn-primary mt-2" :disabled="profileSaving">
              {{ profileSaving ? 'Saving...' : 'Save profile' }}
            </button>
          </form>

          <hr class="my-3">

          <!-- PASSWORD CHANGE FORM -->
          <h6 class="card-title">Change password</h6>

          <div v-if="passwordMsg" class="alert alert-info py-1">{{ passwordMsg }}</div>
          <div v-if="passwordError" class="alert alert-danger py-1">{{ passwordError }}</div>

          <form @submit.prevent="changePassword">
            <div class="row g-2">
              <div class="col-md-4">
                <label class="form-label small">Current password</label>
                <input
                  v-model="passwordForm.current"
                  type="password"
                  class="form-control"
                  autocomplete="current-password"
                >
              </div>
              <div class="col-md-4">
                <label class="form-label small">New password</label>
                <input
                  v-model="passwordForm.new1"
                  type="password"
                  class="form-control"
                  autocomplete="new-password"
                >
              </div>
              <div class="col-md-4">
                <label class="form-label small">Confirm new password</label>
                <input
                  v-model="passwordForm.new2"
                  type="password"
                  class="form-control"
                  autocomplete="new-password"
                >
              </div>
            </div>

            <button class="btn btn-sm btn-outline-primary mt-2" :disabled="passwordSaving">
              {{ passwordSaving ? 'Updating...' : 'Update password' }}
            </button>
          </form>
        </div>
      </div>

      <!-- NAV TABS -->
      <ul class="nav nav-tabs mb-3">
        <li class="nav-item">
          <button
            class="nav-link"
            :class="{active: tab==='dashboard'}"
            @click="tab='dashboard'"
          >
            Appointments
          </button>
        </li>
        <li class="nav-item">
          <button
            class="nav-link"
            :class="{active: tab==='patients'}"
            @click="tab='patients'"
          >
            Patients
          </button>
        </li>
        <li class="nav-item">
          <button
            class="nav-link"
            :class="{active: tab==='availability'}"
            @click="tab='availability'"
          >
            Availability
          </button>
        </li>
      </ul>

      <!-- ================== APPOINTMENTS / DASHBOARD TAB ================== -->
      <div v-if="tab==='dashboard'">
        <div class="d-flex justify-content-between align-items-center mb-2">
          <div class="btn-group btn-group-sm">
            <button
              class="btn"
              :class="windowRange==='day' ? 'btn-primary' : 'btn-outline-primary'"
              @click="setWindow('day')"
            >
              Today
            </button>
            <button
              class="btn"
              :class="windowRange==='week' ? 'btn-primary' : 'btn-outline-primary'"
              @click="setWindow('week')"
            >
              Next 7 days
            </button>
          </div>
          <button
            class="btn btn-sm btn-outline-secondary"
            @click="loadAppointments"
            :disabled="apptsLoading"
          >
            {{ apptsLoading ? 'Refreshing...' : 'Refresh' }}
          </button>
        </div>

        <div v-if="apptsError" class="alert alert-danger mb-2">{{ apptsError }}</div>
        <div v-else-if="apptsLoading" class="mb-2">Loading appointments...</div>

        <table v-if="!apptsLoading" class="table table-sm align-middle">
          <thead>
            <tr>
              <th>ID</th>
              <th>Date / Time</th>
              <th>Patient</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="a in appointments" :key="a.id">
              <td>{{ a.id }}</td>
              <td>{{ a.date }} {{ a.time }}</td>
              <td>{{ a.patient_full_name || ('#' + a.patient_id) }}</td>
              <td>
                <span
                  class="badge"
                  :class="a.status === 'booked'
                    ? 'bg-warning'
                    : a.status === 'completed'
                      ? 'bg-success'
                      : 'bg-secondary'"
                >
                  {{ a.status }}
                </span>
              </td>
              <td>
                <button
                  class="btn btn-sm btn-outline-primary me-1"
                  @click="openTreatment(a)"
                >
                  Treatment
                </button>

                <button
                  v-if="a.status === 'booked'"
                  class="btn btn-sm btn-outline-success me-1"
                  @click="markCompleted(a)"
                  :disabled="statusBusyId === a.id"
                >
                  {{ statusBusyId === a.id ? '...' : 'Done' }}
                </button>

                <button
                  v-if="a.status === 'booked'"
                  class="btn btn-sm btn-outline-danger"
                  @click="cancelAppointment(a)"
                  :disabled="statusBusyId === a.id"
                >
                  {{ statusBusyId === a.id ? '...' : 'Cancel' }}
                </button>
              </td>
            </tr>
            <tr v-if="!apptsLoading && !appointments.length">
              <td colspan="5" class="text small">No appointments found.</td>
            </tr>
          </tbody>
        </table>

        <!-- ================== TREATMENT PANEL ================== -->
        <div v-if="showTreatmentFor" class="mt-4">
          <h5>
            Treatment for #{{ showTreatmentFor.id }}
            ({{ showTreatmentFor.date }} {{ showTreatmentFor.time }},
             Patient: {{ showTreatmentFor.patient_full_name || ('#' + showTreatmentFor.patient_id) }})
          </h5>

          <div v-if="treatmentError" class="alert alert-danger">
            {{ treatmentError }}
          </div>
          <div v-else-if="treatmentLoading">
            Loading treatment...
          </div>
          <div v-else>
            <!-- READ-ONLY VIEW -->
            <div v-if="!treatmentEditMode">
              <p><strong>Diagnosis:</strong> {{ treatmentForm.diagnosis || '-' }}</p>
              <p><strong>Prescription:</strong> {{ treatmentForm.prescription || '-' }}</p>
              <p><strong>Notes:</strong> {{ treatmentForm.notes || '-' }}</p>
              <p><strong>Next visit:</strong> {{ treatmentForm.next_visit_suggested || '-' }}</p>

              <button
                class="btn btn-sm btn-outline-secondary mt-2"
                @click="treatmentEditMode = true"
              >
                Edit
              </button>
            </div>

            <!-- EDIT MODE -->
            <form v-else @submit.prevent="saveTreatment(false)" class="mt-2">
              <div class="mb-2">
                <label class="form-label small">Diagnosis</label>
                <textarea
                  v-model="treatmentForm.diagnosis"
                  class="form-control"
                  rows="2"
                ></textarea>
              </div>
              <div class="mb-2">
                <label class="form-label small">Prescription</label>
                <textarea
                  v-model="treatmentForm.prescription"
                  class="form-control"
                  rows="2"
                ></textarea>
              </div>
              <div class="mb-2">
                <label class="form-label small">Notes</label>
                <textarea
                  v-model="treatmentForm.notes"
                  class="form-control"
                  rows="2"
                ></textarea>
              </div>
              <div class="mb-2">
                <label class="form-label small">Next visit suggested</label>
                <!-- backend expects YYYY-MM-DD -->
                <input
                  v-model="treatmentForm.next_visit_suggested"
                  type="date"
                  class="form-control"
                >
              </div>

              <div class="d-flex gap-2">
                <button
                  type="submit"
                  class="btn btn-primary"
                  :disabled="treatmentLoading"
                >
                  Save
                </button>
                <button
                  type="button"
                  class="btn btn-success"
                  :disabled="treatmentLoading"
                  @click="saveTreatment(true)"
                >
                  Save & mark completed
                </button>
                <button
                  type="button"
                  class="btn btn-outline-secondary ms-auto"
                  @click="treatmentEditMode = false"
                >
                  Cancel
                </button>
              </div>
            </form>
          </div>
        </div>

        <!-- ================== DOCTOR ANALYTICS ================== -->
        <div class="mt-4">
          <h5>My week at a glance</h5>
          <div class="hms-chart-card mt-2">
            <div class="hms-chart-title">Appointments (next 7 days)</div>
            <div class="hms-chart-wrapper">
              <canvas id="doctor-week-chart"></canvas>
            </div>
          </div>
        </div>
      </div>

      <!-- ======================== PATIENTS TAB ======================== -->
      <div v-if="tab==='patients'">
        <div class="row">
          <div class="col-md-5 mb-3">
            <h5>My patients</h5>
            <div v-if="patientError" class="alert alert-danger">{{ patientError }}</div>
            <div v-else-if="patientLoading">Loading patients...</div>

            <ul class="list-group small" v-if="!patientLoading">
              <li
                v-for="p in patientList"
                :key="p.id"
                class="list-group-item d-flex justify-content-between align-items-center"
              >
                <div>
                  <div><strong><strong>{{ p.full_name || ('#' + p.id) }}</strong></div>
                  <div class="text">{{ p.contact_number || '-' }}</div>
                </div>
                <button
                  class="btn btn-sm btn-outline-info"
                  @click="viewPatientHistory(p)"
                >
                  History
                </button>
              </li>
              <li
                v-if="!patientList.length"
                class="list-group-item text small"
              >
                No patients yet.
              </li>
            </ul>
          </div>

          <div class="col-md-7 mb-3">
            <h5 v-if="patientHistoryId">
              Patient history (ID: {{ patientHistoryId }})
            </h5>

            <div v-if="patientHistoryError" class="alert alert-danger">
              {{ patientHistoryError }}
            </div>
            <div v-else-if="patientHistoryLoading">
              Loading history...
            </div>
            <ul class="list-group small" v-else-if="patientHistory.length">
              <li
                v-for="h in patientHistory"
                :key="h.id"
                class="list-group-item"
              >
                <div class="d-flex justify-content-between">
                  <span>
                      <strong>{{ h.date }} {{ h.time }}</strong>
                      – Dr. {{ h.doctor_full_name || h.doctor_username }}
                  </span>
                  <span class="badge bg-secondary">{{ h.status }}</span>
                </div>
                <div
                  v-if="h.treatment && (h.treatment.diagnosis || h.treatment.prescription || h.treatment.notes)"
                  class="mt-1"
                >
                  <div v-if="h.treatment.diagnosis">
                    <strong>Diagnosis:</strong> {{ h.treatment.diagnosis }}
                  </div>
                  <div v-if="h.treatment.prescription">
                    <strong>Rx:</strong> {{ h.treatment.prescription }}
                  </div>
                  <div v-if="h.treatment.notes">
                    <strong>Notes:</strong> {{ h.treatment.notes }}
                  </div>
                  <div v-if="h.treatment.next_visit_suggested">
                    <strong>Next visit:</strong> {{ h.treatment.next_visit_suggested }}
                  </div>
                </div>
              </li>
            </ul>
            <div v-else class="text small">
              No history loaded yet.
            </div>
          </div>
        </div>
      </div>

      <!-- ======================= AVAILABILITY TAB ======================= -->
      <div v-if="tab==='availability'">
        <!-- READ-ONLY AVAILABILITY VIEW -->
        <div class="d-flex justify-content-between align-items-center mb-3">
          <h5>My availability (next 7 days)</h5>
          <button
            class="btn btn-sm btn-outline-secondary"
            @click="loadAvailability"
            :disabled="availabilityLoading"
          >
            {{ availabilityLoading ? 'Refreshing...' : 'Refresh' }}
          </button>
        </div>

        <div v-if="availabilityError" class="alert alert-danger">
          {{ availabilityError }}
        </div>

        <ul
          class="list-group small mb-3"
          v-if="availabilityList && availabilityList.length"
        >
          <li
            v-for="d in availabilityList"
            :key="d.date"
            class="list-group-item"
          >
            <strong>{{ d.date }}</strong>
            <div class="text">
              <span
                v-for="s in d.slots"
                :key="s"
                class="badge bg-light text-dark me-1"
              >
                {{ s }}
              </span>
            </div>
          </li>
        </ul>
        <div
          v-else-if="!availabilityLoading"
          class="text small mb-3"
        >
          No availability set yet.
        </div>

        <!-- EDIT / UPDATE FORM -->
        <h5 class="mb-2">Update availability (next 7 days)</h5>

        <div
          v-if="availMsg"
          class="alert alert-info py-1 mb-2"
        >
          {{ availMsg }}
        </div>
        <div
          v-if="availError"
          class="alert alert-danger py-1 mb-2"
        >
          {{ availError }}
        </div>

        <div class="row g-2 align-items-end mb-3">
          <div class="col-md-3">
            <label class="form-label small">Date</label>
            <input
              v-model="availDate"
              type="date"
              class="form-control"
              :min="availDateMin"
              :max="availDateMax"
            />
          </div>
          <div class="col-md-3">
            <label class="form-label small">From</label>
            <input v-model="availStart" type="time" class="form-control" step="900">
          </div>
          <div class="col-md-3">
            <label class="form-label small">To</label>
            <input v-model="availEnd" type="time" class="form-control" step="900">
          </div>
          <div class="col-md-3">
            <button
              class="btn btn-outline-primary w-100"
              @click="addSlot"
            >
              Add slot
            </button>
          </div>
        </div>

        <div v-if="availabilityDraft.length" class="mb-3">
          <h6>Pending availability</h6>
          <ul class="list-group small">
            <li
              v-for="d in availabilityDraft"
              :key="d.date"
              class="list-group-item"
            >
              <strong>{{ d.date }}</strong>:
              <span
                v-for="(s, idx) in d.slots"
                :key="s + idx"
                class="me-1"
              >
                <span class="badge bg-secondary">{{ s }}</span>
              </span>
            </li>
          </ul>
        </div>

        <button
          class="btn btn-success"
          @click="submitAvailability"
          :disabled="availSubmitting || !availabilityDraft.length"
        >
          {{ availSubmitting ? 'Saving...' : 'Save availability' }}
        </button>

        <div v-if="lastAvailability.length" class="mt-3">
          <h6>Last saved availability (from server)</h6>
          <ul class="list-group small">
            <li
              v-for="d in lastAvailability"
              :key="d.date"
              class="list-group-item"
            >
              <strong>{{ d.date }}</strong>:
              <span
                v-for="(s, idx) in d.slots"
                :key="s + idx"
                class="me-1"
              >
                <span class="badge bg-secondary">{{ s }}</span>
              </span>
            </li>
          </ul>
        </div>

        <p class="text small mt-2">
          Backend enforces: dates within the next 7 days and non-overlapping slots.
        </p>
      </div>
    </div>
  `,
  setup() {
    // ------------------------ Tab state ------------------------
    const tab = ref('dashboard');

    // ---------------- User/profile state ----------------
    const currentUser = ref(null);
    const doctorProfile = ref(null);
    const doctorId = ref(null);

    const showProfile = ref(false);
    const profile = reactive({
      username: '',
      email: '',
      department_id: '',
      bio: '' ,
      full_name: ''
    });
    const profileSaving = ref(false);
    const profileMsg = ref('');

    const departments = ref([]);

    const passwordForm = reactive({
      current: '',
      new1: '',
      new2: ''
    });
    const passwordSaving = ref(false);
    const passwordMsg = ref('');
    const passwordError = ref('');

    const displayName = computed(() => {
      return (
        doctorProfile.value?.full_name ||
        doctorProfile.value?.username ||
        currentUser.value?.full_name ||
        currentUser.value?.username ||
        ''
      );
    });

    // ---------------- Appointments / dashboard state ----------------
    const windowRange = ref('day'); // 'day' | 'week'
    const appointments = ref([]);
    const apptsLoading = ref(false);
    const apptsError = ref(null);
    const statusBusyId = ref(null);

    // ---------------- Charts (Doctor dashboard) ----------------
    const chartLabels = ref([]);
    const chartCounts = ref([]);
    let doctorWeekChart = null;
    function computeDoctorChartData(sourceAppointments) {
      const list = sourceAppointments || [];

      const today = new Date();
      today.setHours(0, 0, 0, 0);

      const labels = [];
      const counts = [];

      for (let offset = 0; offset < 7; offset++) {
        const d = new Date(today);
        d.setDate(today.getDate() + offset);
        const isoDate = d.toISOString().slice(0, 10);

        labels.push(isoDate);

        // booked + completed only
        const c = list.filter(
          a =>
            a.date === isoDate &&
            (a.status === 'booked' || a.status === 'completed')
        ).length;

        counts.push(c);
      }

      chartLabels.value = labels;
      chartCounts.value = counts;
    }


    function renderDoctorWeekChart() {
      const canvas = document.getElementById('doctor-week-chart');
      if (!canvas || !chartLabels.value.length || typeof Chart === 'undefined') {
        return;
      }

      const ctx = canvas.getContext('2d');
      if (!ctx) return;

      if (doctorWeekChart) {
        doctorWeekChart.destroy();
      }

      doctorWeekChart = new Chart(ctx, {
        type: 'bar',
        data: {
          labels: chartLabels.value,
          datasets: [
            {
              label: 'Appointments',
              data: chartCounts.value,
              borderRadius: 6,
              maxBarThickness: 40,
              categoryPercentage: 0.6,
              barPercentage: 0.8
            }
          ]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: {
              display: false
            },
            tooltip: {
              backgroundColor: 'rgba(15,23,42,0.95)',
              borderColor: 'rgba(148,163,184,0.6)',
              borderWidth: 1,
              titleColor: '#e5e7eb',
              bodyColor: '#e5e7eb'
            }
          },
          layout: {
            padding: { top: 10, right: 10, bottom: 10, left: 10 }
          },
          scales: {
            x: {
              ticks: {
                color: '#9ca3af',
                maxRotation: 0,
                autoSkip: true
              },
              grid: { display: false }
            },
            y: {
              beginAtZero: true,
              ticks: {
                color: '#9ca3af',
                precision: 0
              },
              grid: {
                color: 'rgba(55,65,81,0.4)',
                drawBorder: false
              }
            }
          }
        }
      });
    }

    // ---------------------- Treatment state ----------------------
    const showTreatmentFor = ref(null); // currently selected appointment for treatment
    const treatmentForm = reactive({
      diagnosis: '',
      prescription: '',
      notes: '',
      next_visit_suggested: '', // yyyy-mm-dd
    });
    const treatmentLoading = ref(false);
    const treatmentError = ref(null);
    const treatmentEditMode = ref(false); // false = read-only, true = editing

    // -------------------- Patients & history state --------------------
    const patientList = ref([]);
    const patientLoading = ref(false);
    const patientError = ref(null);

    const patientHistory = ref([]);
    const patientHistoryId = ref(null);
    const patientHistoryLoading = ref(false);
    const patientHistoryError = ref(null);

    // --------------------- Availability state ---------------------
    const availDate = ref('');
    const availStart = ref('');
    const availEnd = ref('');
    const availabilityDraft = ref([]); // [{ date, slots: [...] }]
    const lastAvailability = ref([]);
    const availSubmitting = ref(false);
    const availMsg = ref('');
    const availError = ref(null);

    // availability *view* state
    const availabilityList = ref([]);
    const availabilityLoading = ref(false);
    const availabilityError = ref(null);
    const availDateMin = ref('');
    const availDateMax = ref('');

    // ======================== Appointments API ========================
    function setWindow(w) {
      if (windowRange.value === w) return;
      windowRange.value = w;
      loadAppointments();
    }

    async function loadAppointments() {
    apptsLoading.value = true;
    apptsError.value = null;
    try {
      const headers = auth.headers();

      // ---------- TABLE: respect current window (day / week) ----------
      const params = { window: windowRange.value };
      const r = await axios.get('/doctor/dashboard', { headers, params });

      const list = (r.data.appointments || []).filter(
        a => a.status !== 'cancelled'
      );
      appointments.value = list;

      // keep showTreatmentFor in sync if its appointment is still present
      if (showTreatmentFor.value) {
        const match = list.find(a => a.id === showTreatmentFor.value.id);
        showTreatmentFor.value = match || null;
      }

      // ---------- CHART: always next 7 days ----------
      try {
        const chartRes = await axios.get('/doctor/dashboard', {
          headers,
          params: { window: 'week' }
        });
        const chartAppointments = chartRes.data.appointments || [];

        // compute + render chart from *week* data only
        computeDoctorChartData(chartAppointments);
        await nextTick();
        renderDoctorWeekChart();
      } catch (chartErr) {
        console.error('loadAppointments chart fetch failed', chartErr);
        // chart failure shouldn't break the table
      }
    } catch (e) {
      console.error('loadAppointments failed', e);
      apptsError.value =
        e.response?.data?.msg || e.message || 'Failed to load appointments';
    } finally {
      apptsLoading.value = false;
    }
  }

    async function changeStatus(appt, newStatus) {
      const headers = auth.headers();
      statusBusyId.value = appt.id;
      try {
        const r = await axios.post(
          `/doctor/appointment/${appt.id}/status`,
          { status: newStatus },
          { headers }
        );

        const updated = r.data?.appointment;

        if (updated) {
          // update in the appointments array
          const idx = appointments.value.findIndex(a => a.id === updated.id);
          if (idx !== -1) {
            appointments.value[idx] = {
              ...appointments.value[idx],
              ...updated,
            };
          }

          // update the local appt reference
          appt.status = updated.status;
          if (updated.date !== undefined) appt.date = updated.date;
          if (updated.time !== undefined) appt.time = updated.time;

          // keep treatment panel in sync
          if (showTreatmentFor.value && showTreatmentFor.value.id === updated.id) {
            showTreatmentFor.value = {
              ...showTreatmentFor.value,
              ...updated,
            };
          }
          if (updated.status === 'cancelled') {
            appointments.value = appointments.value.filter(
              a => a.id !== updated.id
            );
            if (showTreatmentFor.value && showTreatmentFor.value.id === updated.id) {
              showTreatmentFor.value = null;
            }
          }
        }
      } catch (e) {
        alert(e.response?.data?.msg || e.message || 'Failed to update status');
      } finally {
        statusBusyId.value = null;
      }
    }

    function markCompleted(a) {
      if (!confirm(`Mark appointment #${a.id} as completed?`)) return;
      changeStatus(a, 'completed');
    }

    function cancelAppointment(a) {
      if (!confirm(`Cancel appointment #${a.id}?`)) return;
      changeStatus(a, 'cancelled');
    }

    // ======================== Treatment API ========================
    async function openTreatment(appt) {
      showTreatmentFor.value = appt;
      treatmentLoading.value = true;
      treatmentError.value = null;
      treatmentEditMode.value = false;

      // reset form
      treatmentForm.diagnosis = '';
      treatmentForm.prescription = '';
      treatmentForm.notes = '';
      treatmentForm.next_visit_suggested = '';

      try {
        const headers = auth.headers();
        const r = await axios.get(
          `/doctor/appointment/${appt.id}/treatment`,
          { headers }
        );
        const tr = r.data.treatment;

        if (tr) {
          treatmentForm.diagnosis = tr.diagnosis || '';
          treatmentForm.prescription = tr.prescription || '';
          treatmentForm.notes = tr.notes || '';
          treatmentForm.next_visit_suggested = tr.next_visit_suggested || '';
        }
      } catch (e) {
        console.error('openTreatment failed', e);
        treatmentError.value =
          e.response?.data?.msg || e.message || 'Failed to load treatment';
      } finally {
        treatmentLoading.value = false;
      }
    }

    async function saveTreatment(markCompleted = false) {
      if (!showTreatmentFor.value) return;

      treatmentLoading.value = true;
      treatmentError.value = null;

      try {
        const headers = auth.headers();
        const payload = {
          diagnosis: treatmentForm.diagnosis || null,
          prescription: treatmentForm.prescription || null,
          notes: treatmentForm.notes || null,
          next_visit_suggested: treatmentForm.next_visit_suggested || null,
          mark_completed: !!markCompleted,
        };

        const apptId = showTreatmentFor.value.id;
        await axios.post(
          `/doctor/appointment/${apptId}/treatment`,
          payload,
          { headers }
        );

        // reload appointments so we get updated date/time & status
        await loadAppointments();

        const updated = appointments.value.find(a => a.id === apptId);
        if (updated) {
          showTreatmentFor.value = updated;
        }

        treatmentEditMode.value = false;
      } catch (e) {
        console.error('saveTreatment failed', e);
        treatmentError.value =
          e.response?.data?.msg || e.message || 'Failed to save treatment';
      } finally {
        treatmentLoading.value = false;
      }
    }

    // ========================= Patients API =========================
    async function loadPatients() {
      patientLoading.value = true;
      patientError.value = null;
      try {
        const headers = auth.headers();
        const r = await axios.get('/doctor/patients', { headers });
        patientList.value = r.data.patients || [];
      } catch (e) {
        console.error('loadPatients failed', e);
        patientError.value =
          e.response?.data?.msg || e.message || 'Failed to load patients';
      } finally {
        patientLoading.value = false;
      }
    }

    async function viewPatientHistory(p) {
      patientHistoryLoading.value = true;
      patientHistoryError.value = null;
      patientHistory.value = [];
      patientHistoryId.value = p.id;
      try {
        const headers = auth.headers();
        const r = await axios.get(
          `/doctor/patient/${p.id}/history`,
          { headers }
        );
        patientHistory.value = r.data.history || [];
      } catch (e) {
        console.error('viewPatientHistory failed', e);
        patientHistoryError.value =
          e.response?.data?.msg || e.message || 'Failed to load history';
      } finally {
        patientHistoryLoading.value = false;
      }
    }

    // ======================= Availability API =======================
    function addSlot() {
      availError.value = '';
      availMsg.value = '';

      if (!availDate.value || !availStart.value || !availEnd.value) {
        availError.value = 'Pick date, start and end time first.';
        return;
      }

      if (availEnd.value <= availStart.value) {
        availError.value = 'End time must be after start time.';
        return;
      }

      const slotStr = `${availStart.value.slice(0, 5)}-${availEnd.value.slice(0, 5)}`;

      const existing = availabilityDraft.value.find(
        d => d.date === availDate.value
      );
      if (existing) {
        if (!existing.slots.includes(slotStr)) {
          existing.slots.push(slotStr);
        }
      } else {
        availabilityDraft.value.push({ date: availDate.value, slots: [slotStr] });
      }
    }

    async function submitAvailability() {
      if (!availabilityDraft.value.length) return;
      availSubmitting.value = true;
      availError.value = '';
      availMsg.value = '';

      try {
        const headers = auth.headers();
        const body = { availability: availabilityDraft.value };
        const r = await axios.post(
          '/doctor/availability/update',
          body,
          { headers }
        );
        availMsg.value = 'Availability saved.';
        lastAvailability.value = r.data.availability || [];
        availabilityDraft.value = [];
      } catch (e) {
        console.error('submitAvailability failed', e);
        availError.value =
          e.response?.data?.msg || e.message || 'Failed to update availability';
      } finally {
        availSubmitting.value = false;
      }
    }

    // view-only availability
    async function loadAvailability() {
      if (!doctorId.value) return;
      availabilityLoading.value = true;
      availabilityError.value = null;
      try {
        const headers = auth.headers();
        const r = await axios.get(
          `/doctor/${doctorId.value}/availability`,
          { headers }
        );
        const av = r.data.availability || [];
        availabilityList.value = av;
        lastAvailability.value = av;
      } catch (e) {
        console.error('loadAvailability failed', e);
        availabilityError.value =
          e.response?.data?.msg || e.message || 'Failed to load availability';
      } finally {
        availabilityLoading.value = false;
      }
    }

    // ================= Departments =================
    async function loadDepartments() {
      try {
        const headers = auth.headers();
        const r = await axios.get('/doctor/departments', { headers });
        departments.value = r.data.departments || [];
      } catch (e) {
        console.error('loadDepartments failed', e);
      }
    }

    // =================== Profile / auth ===================
    async function loadProfileAndAvailability() {
      try {
        const headers = auth.headers();

        // who am I?
        const meRes = await axios.get('/auth/me', { headers });
        currentUser.value = meRes.data.user;

        // doctor profile (id, dept, bio, etc.)
        const profRes = await axios.get('/doctor/profile', { headers });
        doctorProfile.value = profRes.data;
        doctorId.value = profRes.data.id;

        profile.username = profRes.data.username || '';
        profile.email = profRes.data.email || '';
        profile.full_name = profRes.data.full_name || '';
        profile.bio = profRes.data.bio || '';
        profile.department_id = profRes.data.department_id
          ? String(profRes.data.department_id)
          : '';

        await loadDepartments();
        await loadAvailability();
      } catch (e) {
        console.error('loadProfileAndAvailability failed', e);
        availabilityError.value =
          e.response?.data?.msg || e.message || 'Failed to load profile/availability';
      }
    }

    async function saveDoctorProfile() {
      profileSaving.value = true;
      profileMsg.value = '';
      try {
        const headers = auth.headers();

        const deptId = profile.department_id
          ? parseInt(profile.department_id, 10)
          : null;

        await axios.put(
          '/doctor/profile',
          {
            username: profile.username,
            email: profile.email,
            department_id: deptId,
            bio: profile.bio,
            full_name: profile.full_name || null
          },
          { headers }
        );

        profileMsg.value = 'Profile updated.';
      } catch (e) {
        console.error('saveDoctorProfile failed', e);
        profileMsg.value =
          e.response?.data?.msg || e.message || 'Failed to save profile';
      } finally {
        profileSaving.value = false;
      }
    }

    async function changePassword() {
      passwordMsg.value = '';
      passwordError.value = '';

      if (!passwordForm.current || !passwordForm.new1 || !passwordForm.new2) {
        passwordError.value = 'Fill all password fields.';
        return;
      }
      if (passwordForm.new1 !== passwordForm.new2) {
        passwordError.value = 'New passwords do not match.';
        return;
      }
      if (passwordForm.new1.length < 6) {
        passwordError.value = 'New password must be at least 6 characters.';
        return;
      }

      passwordSaving.value = true;
      try {
        const headers = auth.headers();
        await axios.post(
          '/auth/change-password',
          {
            old_password: passwordForm.current,
            new_password: passwordForm.new1
          },
          { headers }
        );

        passwordMsg.value = 'Password updated.';
        passwordError.value = '';
        passwordForm.current = '';
        passwordForm.new1 = '';
        passwordForm.new2 = '';
      } catch (e) {
        console.error('changePassword failed', e);
        passwordError.value =
          e.response?.data?.msg || e.message || 'Failed to update password';
      } finally {
        passwordSaving.value = false;
      }
    }

    // =================== Auth / lifecycle helpers ===================
    function logout() {
      auth.clear();
      localStorage.removeItem('hms_role');
      window.location.reload();
    }
    onMounted(() => {
      // limit availability date picker to today..today+7
      const today = new Date();
      const max = new Date();
      max.setDate(today.getDate() + 7);
      const fmt = d => d.toISOString().slice(0, 10);
      availDateMin.value = fmt(today);
      availDateMax.value = fmt(max);

      loadAppointments();
      loadPatients();
      loadProfileAndAvailability();
    });
    return {
      tab,

      // user/profile
      currentUser,
      showProfile,
      profile,
      profileSaving,
      profileMsg,
      departments,
      saveDoctorProfile,
      displayName,

      passwordForm,
      passwordSaving,
      passwordMsg,
      passwordError,
      changePassword,

      // appointments
      windowRange,
      appointments,
      apptsLoading,
      apptsError,
      statusBusyId,

      // treatment
      showTreatmentFor,
      treatmentForm,
      treatmentLoading,
      treatmentError,
      treatmentEditMode,

      // patients
      patientList,
      patientLoading,
      patientError,
      patientHistory,
      patientHistoryId,
      patientHistoryLoading,
      patientHistoryError,

      // availability edit
      availDate,
      availStart,
      availEnd,
      availabilityDraft,
      lastAvailability,
      availSubmitting,
      availMsg,
      availError,
      availDateMin,
      availDateMax,
      // availability view
      availabilityList,
      availabilityLoading,
      availabilityError,

      // methods
      setWindow,
      loadAppointments,
      openTreatment,
      saveTreatment,
      loadPatients,
      viewPatientHistory,
      addSlot,
      submitAvailability,
      loadAvailability,
      loadProfileAndAvailability,
      logout,

      // new status methods
      markCompleted,
      cancelAppointment,
    };
  }
};

export { Doctor };
