import { auth } from '/static/app.js';
const { ref, reactive, onMounted } = Vue;

// Simple list component for appointments (currently unused but kept in case you wire it later)
const AppointmentList = {
  props: ['appts'],
  methods: {
    displayPatient(a) {
      return a.patient_full_name || ('#' + a.patient_id);
    },
    formatStatus(status) {
      if (!status) return '';
      return status.charAt(0).toUpperCase() + status.slice(1);
    }
  },
  template: `
    <div>
      <h6>Appointments</h6>
      <ul class="list-group" v-if="appts && appts.length">
        <li v-for="a in appts"
            :key="a.id"
            class="list-group-item d-flex justify-content-between align-items-start">
          <div>
            <div><strong>{{ a.date }} {{ a.time }}</strong></div>
            <div class="text small">
              Patient: {{ displayPatient(a) }}
            </div>
          </div>
          <div class="badge bg-secondary">{{ formatStatus(a.status) }}</div>
        </li>
      </ul>
      <div v-else class="text small">No appointments found.</div>
    </div>
  `
};

const Admin = {
  components: { AppointmentList },
  template: `
    <div>
      <div class="d-flex justify-content-between align-items-center mb-3">
        <h3>Admin dashboard</h3>
      </div>

      <div v-if="globalError" class="alert alert-danger mb-3">
        {{ globalError }}
      </div>

      <ul class="nav nav-tabs mb-3">
        <li class="nav-item">
          <button class="nav-link" :class="{active: tab==='dashboard'}" @click="tab='dashboard'">Dashboard</button>
        </li>
        <li class="nav-item">
          <button class="nav-link" :class="{active: tab==='doctors'}" @click="tab='doctors'">Doctors</button>
        </li>
        <li class="nav-item">
          <button class="nav-link" :class="{active: tab==='patients'}" @click="tab='patients'">Patients</button>
        </li>
        <li class="nav-item">
          <button class="nav-link" :class="{active: tab==='appointments'}" @click="tab='appointments'">Appointments</button>
        </li>
      </ul>

      <div v-if="tab==='dashboard'">
        <div v-if="dashLoading">Loading dashboard...</div>
        <div v-else-if="dashError" class="alert alert-danger">{{ dashError }}</div>

        <div v-else>
          <div class="row">
            <div class="col-md-6 mb-3">
              <h5>Appointments</h5>
              <p class="mb-1"><strong>Today:</strong> {{ stats.appointments?.today || 0 }}</p>
              <p><strong>Upcoming 7 days:</strong> {{ stats.appointments?.upcoming_7_days || 0 }}</p>

              <h5 class="mt-3">Totals</h5>
              <ul class="list-group">
                <li class="list-group-item d-flex justify-content-between">
                  <span>Users</span><span class="badge bg-secondary">{{ stats.totals?.users || 0 }}</span>
                </li>
                <li class="list-group-item d-flex justify-content-between">
                  <span>Doctors</span><span class="badge bg-secondary">{{ stats.totals?.doctors || 0 }}</span>
                </li>
                <li class="list-group-item d-flex justify-content-between">
                  <span>Patients</span><span class="badge bg-secondary">{{ stats.totals?.patients || 0 }}</span>
                </li>
                <li class="list-group-item d-flex justify-content-between">
                  <span>Appointments</span><span class="badge bg-secondary">{{ stats.totals?.appointments || 0 }}</span>
                </li>
              </ul>
            </div>

            <div class="col-md-6 mb-3">
              <h5>Doctors by department</h5>
              <ul class="list-group">
                <li v-for="d in stats.doctors_by_department || []"
                    :key="d.department_id"
                    class="list-group-item d-flex justify-content-between">
                  <span>{{ d.department_name }}</span>
                  <span class="badge bg-info">{{ d.doctor_count }}</span>
                </li>
                <li v-if="!stats.doctors_by_department || !stats.doctors_by_department.length"
                    class="list-group-item text small">
                  No department data.
                </li>
              </ul>
            </div>
          </div>

          <div class="mt-4">
            <h5>Analytics</h5>
            <div class="hms-analytics-row">
              <div class="hms-chart-card">
                <div class="hms-chart-title">Appointments (next 7 days)</div>
                <div class="hms-chart-wrapper">
                  <canvas id="admin-appt-chart"></canvas>
                </div>
              </div>

              <div class="hms-chart-card">
                <div class="hms-chart-title">Appointments by department</div>
                <div class="hms-chart-wrapper">
                  <canvas id="admin-dept-chart"></canvas>
                </div>
              </div>
            </div>
          </div>

          <div class="card mt-3">
            <div class="card-body">
              <h5>Background Jobs (Celery)</h5>

              <div class="mb-3">
                <h6>Daily Reminder</h6>
                <button class="btn btn-sm btn-outline-primary"
                        @click="runDailyReminder"
                        :disabled="dailyBusy">
                  {{ dailyBusy ? 'Running...' : 'Run daily reminder now' }}
                </button>
                <div class="small mt-1 text-monospace" v-if="dailyTaskId">
                  Task ID: {{ dailyTaskId }}
                </div>
                <div class="small mt-1" v-if="dailyError">
                  <span class="text-danger">{{ dailyError }}</span>
                </div>
              </div>

              <hr>

              <div>
                <h6>Monthly Report</h6>
                <div class="row g-2 mb-2">
                  <div class="col-md-3">
                    <input v-model.number="reportYear"
                           type="number"
                           class="form-control"
                           placeholder="Year (e.g. 2025)">
                  </div>
                  <div class="col-md-3">
                    <input v-model.number="reportMonth"
                           type="number"
                           class="form-control"
                           placeholder="Month (1-12)">
                  </div>
                  <div class="col-md-3">
                    <button class="btn btn-sm btn-outline-primary w-100"
                            @click="runMonthlyReport"
                            :disabled="reportBusy">
                      {{ reportBusy ? 'Starting...' : 'Run report' }}
                    </button>
                  </div>
                </div>

                <div class="small text-monospace" v-if="reportTaskId">
                  Task ID: {{ reportTaskId }}
                </div>
                <div class="small mt-1" v-if="reportState">
                  State: {{ reportState }}
                </div>

                <div class="mt-2">
                  <button class="btn btn-sm btn-outline-secondary me-2"
                          :disabled="!reportTaskId || reportCheckBusy"
                          @click="checkMonthlyReport">
                    {{ reportCheckBusy ? 'Checking...' : 'Check status' }}
                  </button>
                  <button class="btn btn-sm btn-success"
                          v-if="reportDownloadPath"
                          @click="downloadMonthlyReport">
                    Download Monthly Report
                  </button>
                </div>
                <div class="small mt-1 text-danger" v-if="reportError">
                  {{ reportError }}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div v-if="tab==='doctors'">
        <div class="row">
          <div class="col-md-7 mb-3">
            <div class="d-flex justify-content-between align-items-center mb-2">
              <h5>Doctors</h5>
              <button class="btn btn-sm btn-outline-secondary"
                      @click="loadDoctors"
                      :disabled="docLoading">
                {{ docLoading ? 'Refreshing...' : 'Refresh' }}
              </button>
            </div>

            <div class="row g-2 mb-3">
              <div class="col-md-4">
                <input v-model="docSearch.name"
                       class="form-control"
                       placeholder="Search by name">
              </div>
              <div class="col-md-4">
                <input v-model="docSearch.specialization"
                       class="form-control"
                       placeholder="Specialization (search)">
              </div>
              <div class="col-md-4">
                <button class="btn btn-primary w-100" @click="loadDoctors">Search</button>
              </div>
            </div>

            <div v-if="docError" class="alert alert-danger mb-2">{{ docError }}</div>

            <table class="table table-sm align-middle">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Doctor</th>
                  <th>Dept</th>
                  <th>Bio</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                <template v-for="d in doctors" :key="d.id">
                  <tr>
                    <td>{{ d.id }}</td>
                    <td>
                      <div>{{ d.full_name || ('Doctor #' + d.id) }}</div>
                      <div class="text small text-muted">
                        ID: #{{ d.id }}
                      </div>
                    </td>
                    <td>{{ departmentName(d.department_id) || d.department_id || '-' }}</td>
                    <td>
                      <div class="small text-truncate" style="max-width: 260px;">
                        {{ d.bio || '—' }}
                      </div>
                    </td>
                    <td>
                      <span class="badge" :class="d.is_active ? 'bg-success' : 'bg-secondary'">
                        {{ d.is_active ? 'Active' : 'Inactive' }}
                      </span>
                    </td>
                    <td>
                      <div class="btn-group btn-group-sm">
                        <button class="btn btn-outline-primary"
                                @click="startEditDoctor(d)">
                          Edit
                        </button>

                        <button class="btn"
                                :class="d.is_active ? 'btn-outline-danger' : 'btn-outline-success'"
                                @click="toggleDoctorStatus(d)"
                                :disabled="deletingId === d.id">
                          {{ deletingId === d.id ? '...' : (d.is_active ? 'Deactivate' : 'Activate') }}
                        </button>

                        <button class="btn btn-outline-info"
                                @click="viewDoctorHistory(d)">
                          History
                        </button>
                      </div>
                    </td>
                  </tr>

                  <!-- Inline edit row -->
                  <tr v-if="editDoctor.id === d.id">
                    <td colspan="6">
                      <div class="card card-body bg-light">
                        <h6 class="mb-2">Edit doctor (ID: {{ editDoctor.id }})</h6>
                        <form @submit.prevent="saveEditDoctor">
                          <div class="mb-2">
                            <label class="form-label small">Username (login)</label>
                            <input v-model="editDoctor.username" class="form-control" required>
                          </div>
                          <div class="mb-2">
                            <label class="form-label small">Full name</label>
                            <input v-model="editDoctor.full_name" class="form-control">
                          </div>
                          <div class="mb-2">
                            <label class="form-label small">Email</label>
                            <input v-model="editDoctor.email" type="email" class="form-control">
                          </div>
                          <div class="mb-2">
                            <label class="form-label small">Department</label>
                            <select v-model="editDoctor.department_id" class="form-select">
                              <option :value="null">Select department</option>
                              <option v-for="dep in departmentOptions"
                                      :key="dep.department_id"
                                      :value="dep.department_id">
                                {{ dep.department_name }}
                              </option>
                            </select>
                          </div>

                          <div class="mb-2">
                            <label class="form-label small">Bio</label>
                            <textarea v-model="editDoctor.bio" class="form-control" rows="2"></textarea>
                          </div>

                          <div class="d-flex gap-2">
                            <button class="btn btn-primary" :disabled="savingEdit">
                              {{ savingEdit ? 'Saving...' : 'Save changes' }}
                            </button>
                            <button type="button"
                                    class="btn btn-outline-secondary"
                                    @click="cancelEditDoctor">
                              Cancel
                            </button>
                          </div>
                        </form>
                      </div>
                    </td>
                  </tr>
                </template>

                <tr v-if="!docLoading && !doctors.length">
                  <td colspan="6" class="text small">No doctors found.</td>
                </tr>
              </tbody>
            </table>

            <div v-if="doctorHistory.length" class="mt-3">
              <h6>Doctor Appointment History (Doctor ID: {{ doctorHistoryDoctorId }})</h6>
              <ul class="list-group small">
                <li v-for="h in doctorHistory"
                    :key="h.id"
                    class="list-group-item">
                  <div class="d-flex justify-content-between align-items-center">
                    <div>
                      <strong>{{ h.date }} {{ h.time }}</strong>
                      – Patient {{ h.patient_full_name || ('#' + h.patient_id) }} – {{ formatStatus(h.status) }}
                    </div>
                    <button class="btn btn-sm btn-outline-info"
                            @click="toggleDoctorHistorySummary(h)">
                      {{ doctorSummaryOpen === h.id ? 'Hide' : 'Summary' }}
                    </button>
                  </div>

                  <div v-if="doctorSummaryOpen === h.id" class="mt-2 border-top pt-2">
                    <div v-if="doctorSummaries[h.id] && !doctorSummaries[h.id].error">
                      <div class="fw-bold mb-1">
                        {{ doctorSummaries[h.id].date }} {{ doctorSummaries[h.id].time }}
                        – Dr. {{ doctorSummaries[h.id].doctor_full_name || ('#' + doctorSummaries[h.id].doctor_id) }}
                      </div>
                      <div class="badge bg-secondary mb-2">
                        {{ formatStatus(doctorSummaries[h.id].status) }}
                      </div>

                      <div v-if="doctorSummaries[h.id].treatment">
                        <div><strong>Diagnosis:</strong> {{ doctorSummaries[h.id].treatment.diagnosis || '—' }}</div>
                        <div v-if="doctorSummaries[h.id].treatment.prescription">
                          <strong>Rx:</strong> {{ doctorSummaries[h.id].treatment.prescription }}
                        </div>
                        <div v-if="doctorSummaries[h.id].treatment.notes">
                          <strong>Notes:</strong> {{ doctorSummaries[h.id].treatment.notes }}
                        </div>
                        <div v-if="doctorSummaries[h.id].treatment.next_visit_suggested">
                          <strong>Next visit:</strong> {{ doctorSummaries[h.id].treatment.next_visit_suggested }}
                        </div>
                      </div>
                      <div v-else class="text small">
                        No treatment details recorded.
                      </div>
                    </div>
                    <div v-else class="text small">
                      {{ doctorSummaries[h.id]?.error || 'Loading summary...' }}
                    </div>
                  </div>
                </li>
              </ul>
            </div>
          </div>

          <div class="col-md-5 mb-3">
            <h5>Add new doctor</h5>
            <div v-if="createDocMsg" class="alert alert-info py-1">{{ createDocMsg }}</div>
            <form @submit.prevent="createDoctor">
              <div class="mb-2">
                <label class="form-label small">Username (login)</label>
                <input v-model="newDoctor.username"
                       class="form-control"
                       placeholder="doctor.manas01"
                       required>
                <div class="form-text">Used only for login (must be unique).</div>
              </div>

              <div class="mb-2">
                <label class="form-label small">Doctor name (display)</label>
                <input v-model="newDoctor.full_name"
                       class="form-control"
                       placeholder="Manas Mazumdar">
              </div>

              <div class="mb-2">
                <label class="form-label small">Email</label>
                <input v-model="newDoctor.email"
                       type="email"
                       class="form-control"
                       placeholder="doctor@example.com">
              </div>

              <div class="mb-2">
                <label class="form-label small">Password</label>
                <input v-model="newDoctor.password"
                       type="password"
                       class="form-control"
                       placeholder="Set a secure password"
                       required>
              </div>

              <div class="mb-2">
                <label class="form-label small">Department</label>
                <select v-model="newDoctor.department_id" class="form-select">
                  <option :value="null">Select department</option>
                  <option v-for="d in departmentOptions"
                          :key="d.department_id"
                          :value="d.department_id">
                    {{ d.department_name }}
                  </option>
                </select>
              </div>

              <div class="mb-2">
                <label class="form-label small">Bio</label>
                <textarea v-model="newDoctor.bio"
                          class="form-control"
                          rows="2"
                          placeholder="Short profile, experience, etc."></textarea>
              </div>

              <button class="btn btn-success w-100" :disabled="creatingDoctor">
                {{ creatingDoctor ? 'Creating...' : 'Create doctor' }}
              </button>
            </form>
          </div>
        </div>
      </div>

      <div v-if="tab==='patients'">
        <div class="row">
          <div class="col-md-5 mb-3">
            <h5>Search patients</h5>
            <form @submit.prevent="searchPatients">
              <div class="mb-2">
                <input v-model="patientQuery"
                       class="form-control"
                       placeholder="Name / ID / contact">
              </div>
              <button class="btn btn-primary w-100" :disabled="patientLoading">
                {{ patientLoading ? 'Searching...' : 'Search' }}
              </button>
            </form>
            <div v-if="patientError" class="alert alert-danger mt-2">{{ patientError }}</div>

            <ul class="list-group mt-3 small">
              <li v-for="p in patients"
                  :key="p.id"
                  class="list-group-item d-flex justify-content-between align-items-center">
                <div>
                  <div>
                    <strong>{{ p.full_name || ('#' + p.id) }}</strong>
                    <span class="badge ms-2"
                          :class="p.is_active ? 'bg-success' : 'bg-secondary'">
                      {{ p.is_active ? 'Active' : 'Inactive' }}
                    </span>
                  </div>
                  <div class="text small">{{ p.contact_number || '-' }}</div>
                </div>
                <div class="btn-group btn-group-sm">
                  <button class="btn btn-outline-info" @click="viewPatientHistory(p)">
                    History
                  </button>
                  <button class="btn"
                          :class="p.is_active ? 'btn-outline-danger' : 'btn-outline-success'"
                          @click="togglePatientStatus(p)"
                          :disabled="patientBusyId === p.id">
                    {{ patientBusyId === p.id
                        ? '...'
                        : (p.is_active ? 'Deactivate' : 'Activate') }}
                  </button>
                </div>
              </li>
            </ul>
          </div>

          <div class="col-md-7 mb-3">
            <h5 v-if="patientHistoryPatientId">Patient history (ID: {{ patientHistoryPatientId }})</h5>
            <div v-if="patientHistory.length">
              <ul class="list-group small">
                <li v-for="h in patientHistory"
                    :key="h.id"
                    class="list-group-item">
                  <div class="d-flex justify-content-between">
                    <span>
                      <strong>{{ h.date }} {{ h.time }}</strong>
                      – Dr. {{ h.doctor_full_name || ('#' + h.doctor_id) }}
                    </span>
                    <span class="badge bg-secondary">{{ formatStatus(h.status) }}</span>
                  </div>
                  <div v-if="h.treatment && h.treatment.diagnosis" class="mt-1">
                    <div><strong>Diagnosis:</strong> {{ h.treatment.diagnosis }}</div>
                    <div v-if="h.treatment.prescription"><strong>Rx:</strong> {{ h.treatment.prescription }}</div>
                    <div v-if="h.treatment.next_visit_suggested">
                      <strong>Next visit:</strong> {{ h.treatment.next_visit_suggested }}</div>
                  </div>
                </li>
              </ul>
            </div>
            <div v-else class="text small">
              No history loaded yet.
            </div>
          </div>
        </div>
      </div>

      <div v-if="tab==='appointments'">
        <div class="d-flex justify-content-between align-items-center mb-2">
          <h5>All appointments</h5>
          <button class="btn btn-sm btn-outline-secondary"
                  @click="loadAppointments"
                  :disabled="apptLoading">
            {{ apptLoading ? 'Refreshing...' : 'Refresh' }}
          </button>
        </div>

        <div class="row g-2 mb-2">
          <div class="col-md-4">
            <select v-model="apptStatusFilter" class="form-select">
              <option value="">Status: All</option>
              <option value="booked">Booked</option>
              <option value="completed">Completed</option>
              <option value="cancelled">Cancelled</option>
            </select>
          </div>
          <div class="col-md-2">
            <button class="btn btn-primary w-100" @click="loadAppointments">Apply</button>
          </div>
        </div>

        <div v-if="apptError" class="alert alert-danger mb-2">{{ apptError }}</div>

        <table class="table table-sm align-middle">
          <thead>
            <tr>
              <th>ID</th>
              <th>Date / Time</th>
              <th>Doctor</th>
              <th>Patient</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="a in appointments" :key="a.id">
              <tr>
                <td>{{ a.id }}</td>
                <td>{{ a.date }} {{ a.time }}</td>
                <td>Dr. {{ a.doctor_full_name || ('#' + a.doctor_id) }}</td>
                <td>{{ a.patient_full_name || ('#' + a.patient_id) }}</td>
                <td>{{ formatStatus(a.status) }}</td>
                <td>
                  <div class="btn-group btn-group-sm">
                    <button class="btn btn-outline-info"
                            @click="toggleAppointmentSummary(a)">
                      {{ apptSummaryOpen === a.id ? 'Hide' : 'Summary' }}
                    </button>
                    <button v-if="a.status === 'booked'"
                            class="btn btn-outline-danger"
                            @click="cancelAppointment(a)"
                            :disabled="apptBusyId === a.id">
                      {{ apptBusyId === a.id ? '...' : 'Cancel' }}
                    </button>
                  </div>
                  <span v-if="a.status !== 'booked'"
                        class="text small ms-2">—</span>
                </td>
              </tr>

              <tr v-if="apptSummaryOpen === a.id">
                <td colspan="6">
                  <div v-if="apptSummaries[a.id] && !apptSummaries[a.id].error">
                    <div class="fw-bold mb-1">
                      {{ apptSummaries[a.id].date }} {{ apptSummaries[a.id].time }}
                      – Dr. {{ apptSummaries[a.id].doctor_full_name || ('#' + apptSummaries[a.id].doctor_id) }}
                    </div>
                    <div class="badge bg-secondary mb-2">
                      {{ formatStatus(apptSummaries[a.id].status) }}
                    </div>

                    <div v-if="apptSummaries[a.id].treatment">
                      <div><strong>Diagnosis:</strong> {{ apptSummaries[a.id].treatment.diagnosis || '—' }}</div>
                      <div v-if="apptSummaries[a.id].treatment.prescription">
                        <strong>Rx:</strong> {{ apptSummaries[a.id].treatment.prescription }}
                      </div>
                      <div v-if="apptSummaries[a.id].treatment.notes">
                        <strong>Notes:</strong> {{ apptSummaries[a.id].treatment.notes }}
                      </div>
                      <div v-if="apptSummaries[a.id].treatment.next_visit_suggested">
                        <strong>Next visit:</strong> {{ apptSummaries[a.id].treatment.next_visit_suggested }}
                      </div>
                    </div>
                    <div v-else class="text small">
                      No treatment details recorded.
                    </div>
                  </div>
                  <div v-else class="text small">
                    {{ apptSummaries[a.id]?.error || 'Loading summary...' }}
                  </div>
                </td>
              </tr>
            </template>

            <tr v-if="!apptLoading && !appointments.length">
              <td colspan="6" class="text small">No appointments found.</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  `,
  setup () {
    // ===== GLOBAL / NAV =====
    const tab = ref('dashboard');
    const globalError = ref(null);

    // ===== DASHBOARD =====
    const stats = ref({});
    const dashLoading = ref(true);
    const dashError = ref(null);
    const departmentOptions = ref([]);

    // Analytics charts
    const weeklyAnalytics = ref(null);

    // ===== CHART INSTANCES FOR ADMIN DASHBOARD =====
    let apptChart = null;
    let deptChart = null;

    function renderAdminCharts() {
      if (!weeklyAnalytics.value) return;
      const data = weeklyAnalytics.value || {};

      // ------------ Appointments (next 7 days) ------------
      const apptCtx = document.getElementById('admin-appt-chart');

      // raw keys from API
      const apptDateKeys = Object.keys(data.by_day || {}).sort();
      const apptCounts = apptDateKeys.map(d => data.by_day[d] || 0);

      // format YYYY-MM-DD -> DD-MM (25-11)
      function formatChartDateLabel(iso) {
        if (!iso) return iso;
        const parts = iso.split('-'); // [yyyy, mm, dd]
        if (parts.length !== 3) return iso;
        const [y, m, d] = parts;
        return `${d}-${m}`;
      }

      const apptLabels = apptDateKeys.map(formatChartDateLabel);

      if (apptCtx && apptLabels.length) {
        if (apptChart) apptChart.destroy();

        apptChart = new Chart(apptCtx, {
          type: 'bar',
          data: {
            labels: apptLabels,
            datasets: [
              {
                label: 'Appointments',
                data: apptCounts,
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
                  autoSkip: false,
                  maxTicksLimit: 7
                },
                grid: {
                  display: false
                }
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
      // ------------ Appointments by department (doughnut) ------------
      const deptCtx = document.getElementById('admin-dept-chart');
      const deptLabels = Object.keys(data.by_department || {});
      const deptCounts = deptLabels.map(k => data.by_department[k] || 0);

      if (deptCtx && deptLabels.length) {
        if (deptChart) deptChart.destroy();

        const palette = [
          '#3b82f6', // blue
          '#22c55e', // green
          '#f97316', // orange
          '#eab308', // yellow
          '#ec4899', // pink
          '#8b5cf6', // violet
          '#06b6d4', // cyan
          '#f43f5e'  // red
        ];
        const bgColors = deptLabels.map((_, i) => palette[i % palette.length]);

        deptChart = new Chart(deptCtx, {
          type: 'doughnut',
          data: {
            labels: deptLabels,
            datasets: [
              {
                data: deptCounts,
                backgroundColor: bgColors,          // inner fill
                hoverBackgroundColor: bgColors,
                borderWidth: 2,
                borderColor: '#020617',             // dark outline
                hoverBorderWidth: 3,
                hoverBorderColor: '#f9fafb'
              }
            ]
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: '60%',
            rotation: -90,
            plugins: {
              legend: {
                position: 'bottom',
                labels: {
                  color: '#e5e7eb',
                  usePointStyle: true,
                  pointStyle: 'circle',
                  padding: 16,
                  boxWidth: 10
                }
              },
              tooltip: {
                backgroundColor: 'rgba(15,23,42,0.95)',
                borderColor: 'rgba(148,163,184,0.6)',
                borderWidth: 1,
                titleColor: '#e5e7eb',
                bodyColor: '#e5e7eb',
                callbacks: {
                  label(context) {
                    const label = context.label || '';
                    const value = context.parsed || 0;
                    const meta = context.chart._metasets?.[0];
                    const total = meta?.total || 0;
                    const pct = total ? ((value / total) * 100).toFixed(1) : 0;
                    return `${label}: ${value} (${pct}%)`;
                  }
                }
              }
            },
            layout: {
              padding: { top: 10, right: 10, bottom: 10, left: 10 }
            }
          }
        });
      }
    }

    // ===== BACKGROUND JOBS (CELERY) =====
    const dailyBusy = ref(false);
    const dailyTaskId = ref(null);
    const dailyError = ref(null);

    const reportYear = ref(new Date().getFullYear());
    const reportMonth = ref(new Date().getMonth() + 1);
    const reportBusy = ref(false);
    const reportTaskId = ref(null);
    const reportState = ref(null);
    const reportDownloadPath = ref(null);
    const reportCheckBusy = ref(false);
    const reportError = ref(null);

    // ===== APPOINTMENTS =====
    const appointments = ref([]);
    const apptLoading = ref(true);
    const apptError = ref(null);
    const apptStatusFilter = ref('');
    const apptBusyId = ref(null);
    const apptSummaries = ref({});
    const apptSummaryOpen = ref(null);

    // ===== DOCTORS =====
    const doctors = ref([]);
    const docLoading = ref(true);
    const docError = ref(null);
    const docSearch = reactive({ name: '', specialization: '' });
    const deletingId = ref(null);

    const doctorHistory = ref([]);
    const doctorHistoryDoctorId = ref(null);
    const doctorSummaries = ref({});
       const doctorSummaryOpen = ref(null);

    const newDoctor = reactive({
      username: '',
      full_name: '',
      email: '',
      password: '',
      department_id: null,
      bio: ''
    });
    const creatingDoctor = ref(false);
    const createDocMsg = ref('');

    const editDoctor = reactive({
      id: null,
      username: '',
      email: '',
      full_name: '',
      department_id: null,
      bio: ''
    });
    const savingEdit = ref(false);

    // ===== AVAILABILITY BUILDER =====
    const availabilitySlots = ref([]);
    const availDate = ref('');
    const availStart = ref('09:00');
    const availEnd = ref('10:00');

    const allTimes = [];
    for (let h = 0; h < 24; h++) {
      for (let m = 0; m < 60; m += 30) {
        const hh = String(h).padStart(2, '0');
        const mm = String(m).padStart(2, '0');
        allTimes.push(`${hh}:${mm}`);
      }
    }

    // ===== PATIENTS =====
    const patientQuery = ref('');
    const patients = ref([]);
    const patientLoading = ref(false);
    const patientError = ref(null);
    const patientHistory = ref([]);
    const patientHistoryPatientId = ref(null);
    const patientBusyId = ref(null);

    // ===== HELPERS =====
    function timeToMinutes(t) {
      const [hh, mm] = t.split(':').map(x => parseInt(x, 10));
      if (Number.isNaN(hh) || Number.isNaN(mm)) return null;
      return hh * 60 + mm;
    }

    function departmentName(id) {
      const item = departmentOptions.value.find(d => d.department_id === id);
      return item ? item.department_name : null;
    }

    function formatStatus(status) {
      if (!status) return '';
      return status.charAt(0).toUpperCase() + status.slice(1);
    }

    // ===== AVAILABILITY ACTIONS =====
    function addAvailabilitySlot() {
      if (!availDate.value) {
        alert('Choose a date for availability');
        return;
      }
      const sMin = timeToMinutes(availStart.value);
      const eMin = timeToMinutes(availEnd.value);
      if (sMin == null || eMin == null || eMin <= sMin) {
        alert('End time must be after start time');
        return;
      }
      availabilitySlots.value.push({
        date: availDate.value,
        start: availStart.value,
        end: availEnd.value
      });
    }

    function removeAvailabilitySlot(idx) {
      availabilitySlots.value.splice(idx, 1);
    }

    // ===== DASHBOARD LOAD =====
    async function loadDashboard() {
      dashLoading.value = true;
      dashError.value = null;
      try {
        const headers = auth.headers();
        const r = await axios.get('/admin/dashboard', { headers });
        stats.value = r.data;
        departmentOptions.value = r.data.doctors_by_department || [];
      } catch (e) {
        console.error('loadDashboard failed', e);
        dashError.value = e.response?.data?.msg || e.message || 'Failed to load dashboard';
      } finally {
        dashLoading.value = false;
      }
    }

    // ===== DASHBOARD ANALYTICS =====
    async function loadWeeklyAnalytics() {
      try {
        const headers = auth.headers();
        const r = await axios.get('/admin/analytics/weekly', { headers });
        weeklyAnalytics.value = r.data;
        renderAdminCharts();
      } catch (e) {
        console.error('loadWeeklyAnalytics failed', e);
      }
    }

    // ===== BACKGROUND JOB ACTIONS (CELERY) =====
    async function runDailyReminder() {
      dailyBusy.value = true;
      dailyError.value = null;
      try {
        const r = await axios.post(
          '/admin/reminders/daily/trigger',
          {},
          { headers: auth.headers() }
        );
        dailyTaskId.value = r.data.task_id || null;
      } catch (e) {
        console.error('runDailyReminder failed', e);
        dailyError.value =
          e.response?.data?.msg || e.message || 'Failed to trigger daily reminder';
      } finally {
        dailyBusy.value = false;
      }
    }

    async function runMonthlyReport() {
      reportBusy.value = true;
      reportError.value = null;
      reportTaskId.value = null;
      reportState.value = null;
      reportDownloadPath.value = null;

      try {
        const body = {
          year: reportYear.value || null,
          month: reportMonth.value || null
        };
        const r = await axios.post(
          '/admin/reports/monthly/trigger',
          body,
          { headers: auth.headers() }
        );
        reportTaskId.value = r.data.task_id || null;
      } catch (e) {
        console.error('runMonthlyReport failed', e);
        reportError.value =
          e.response?.data?.msg || e.message || 'Failed to trigger monthly report';
      } finally {
        reportBusy.value = false;
      }
    }

    async function checkMonthlyReport() {
      if (!reportTaskId.value) return;
      reportCheckBusy.value = true;
      reportError.value = null;
      try {
        const r = await axios.get(
          `/admin/reports/status/${reportTaskId.value}`,
          { headers: auth.headers() }
        );
        reportState.value = r.data.state;
        const result = r.data.result;
        if (r.data.state === 'SUCCESS' && result && result.status === 'SUCCESS') {
          if (Array.isArray(result.files) && result.files.length > 0) {
            reportDownloadPath.value = result.files[0];
          }
        }
      } catch (e) {
        console.error('checkMonthlyReport failed', e);
        reportError.value =
          e.response?.data?.msg || e.message || 'Failed to check report status';
      } finally {
        reportCheckBusy.value = false;
      }
    }

    async function downloadMonthlyReport() {
      if (!reportDownloadPath.value) return;
      try {
        const r = await axios.get('/admin/reports/download', {
          headers: auth.headers(),
          params: { path: reportDownloadPath.value },
          responseType: 'blob'
        });
        const blob = new Blob([r.data], { type: 'text/html' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'monthly_report.html';
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
      } catch (e) {
        console.error('downloadMonthlyReport failed', e);
        reportError.value =
          e.response?.data?.msg || e.message || 'Failed to download report';
      }
    }

    // ===== APPOINTMENT LOAD / ACTIONS =====
    async function loadAppointments() {
      apptLoading.value = true;
      apptError.value = null;
      try {
        const headers = auth.headers();
        const params = {};
        if (apptStatusFilter.value) params.status = apptStatusFilter.value;

        const r = await axios.get('/admin/appointments', { headers, params });
        const list = r.data.appointments || [];

        // Sort by most recent (latest date+time) first
        list.sort((a, b) => {
          const da = new Date(`${a.date}T${a.time}:00`);
          const db = new Date(`${b.date}T${b.time}:00`);
          return db - da; // descending
        });

        appointments.value = list;
      } catch (e) {
        console.error('loadAppointments failed', e);
        apptError.value =
          e.response?.data?.msg || e.message || 'Failed to load appointments';
      } finally {
        apptLoading.value = false;
      }
    }

    async function toggleAppointmentSummary(a) {
      if (apptSummaryOpen.value === a.id) {
        apptSummaryOpen.value = null;
        return;
      }

      if (!apptSummaries.value[a.id]) {
        try {
          const headers = auth.headers();
          const r = await axios.get(`/admin/patient/${a.patient_id}/history`, { headers });
          const hist = r.data.history || [];
          const match = hist.find(h => h.id === a.id) || null;
          if (!match) {
            apptSummaries.value[a.id] = {
              error: 'No treatment recorded for this appointment.'
            };
          } else {
            apptSummaries.value[a.id] = match;
          }
        } catch (e) {
          apptSummaries.value[a.id] = {
            error: e.response?.data?.msg || e.message || 'Failed to load summary'
          };
        }
      }

      apptSummaryOpen.value = a.id;
    }

    async function cancelAppointment(a) {
      if (a.status !== 'booked') return;

      const ok = confirm(`Cancel appointment #${a.id} for ${a.date} ${a.time}?`);
      if (!ok) return;

      try {
        apptBusyId.value = a.id;
        const headers = auth.headers();
        await axios.post(
          `/admin/appointment/${a.id}/status`,
          { status: 'cancelled' },
          { headers }
        );
        a.status = 'cancelled';
      } catch (e) {
        alert(
          e.response?.data?.msg ||
          e.message ||
          'Failed to cancel appointment'
        );
      } finally {
        apptBusyId.value = null;
      }
    }

    // ===== DOCTOR ACTIONS =====
    async function loadDoctors() {
      docLoading.value = true;
      docError.value = null;
      try {
        const headers = auth.headers();
        const params = {};
        if (docSearch.name) params.name = docSearch.name;
        if (docSearch.specialization) params.specialization = docSearch.specialization;
        const r = await axios.get('/admin/doctors', { headers, params });
        doctors.value = r.data.doctors || [];
      } catch (e) {
        console.error('loadDoctors failed', e);
        docError.value =
          e.response?.data?.msg || e.message || 'Failed to load doctors';
      } finally {
        docLoading.value = false;
      }
    }

    async function toggleDoctorStatus(d) {
      const makeInactive = d.is_active;
      const displayName = d.full_name || d.username || `#${d.id}`;
      const doctorLabel = displayName.startsWith('Dr.')
        ? displayName
        : `Doctor ${displayName}`;
      const confirmText = makeInactive
        ? `Deactivate (blacklist) ${doctorLabel}?`
        : `Activate ${doctorLabel}?`;

      const ok = confirm(confirmText);
      if (!ok) return;

      try {
        deletingId.value = d.id;
        const headers = auth.headers();

        if (makeInactive) {
          await axios.delete(`/admin/doctor/${d.id}`, {
            headers,
            params: { hard: false }
          });
          d.is_active = false;
        } else {
          await axios.post(`/admin/user/${d.user_id}/activate`, {}, { headers });
          d.is_active = true;
        }
      } catch (e) {
        alert(
          e.response?.data?.msg ||
          e.message ||
          (makeInactive ? 'Failed to deactivate doctor' : 'Failed to activate doctor')
        );
      } finally {
        deletingId.value = null;
      }
    }

    async function viewDoctorHistory(d) {
      try {
        const headers = auth.headers();
        const r = await axios.get(`/admin/doctor/${d.id}/history`, { headers });
        doctorHistory.value = r.data.history || [];
        doctorHistoryDoctorId.value = d.id;
        tab.value = 'doctors';
      } catch (e) {
        alert(e.response?.data?.msg || e.message || 'Failed to load doctor history');
      }
    }

    function startEditDoctor(d) {
      if (!d) {
        console.warn('startEditDoctor(): invalid doctor row', d);
        return;
      }

      editDoctor.id = d.id;
      editDoctor.username = d.username || '';
      editDoctor.email = d.email || '';
      editDoctor.full_name = d.full_name || '';
      editDoctor.department_id = d.department_id ?? null;
      editDoctor.bio = d.bio || '';
    }

    function cancelEditDoctor() {
      editDoctor.id = null;
      editDoctor.username = '';
      editDoctor.email = '';
      editDoctor.full_name = '';
      editDoctor.department_id = null;
      editDoctor.bio = '';
    }

    async function saveEditDoctor() {
      if (!editDoctor.id) return;
      savingEdit.value = true;
      try {
        const headers = auth.headers();

        // derive specialization from selected department (same as createDoctor)
        let specialization = null;
        if (editDoctor.department_id) {
          const dep = departmentOptions.value.find(
            x => x.department_id === editDoctor.department_id
          );
          specialization = dep ? dep.department_name : null;
        }

        const payload = {
          username: editDoctor.username,
          email: editDoctor.email || null,
          full_name: editDoctor.full_name || null,
          department_id: editDoctor.department_id || null,
          bio: editDoctor.bio || null,
          specialization
        };

        const r = await axios.put(`/admin/doctor/${editDoctor.id}`, payload, { headers });

        const updated = r.data.doctor;
        const idx = doctors.value.findIndex(x => x.id === updated.id);
        if (idx !== -1) {
          doctors.value.splice(idx, 1, updated);
        }

        cancelEditDoctor();
      } catch (e) {
        console.error('saveEditDoctor failed', e);
        alert(
          e.response?.data?.msg ||
          e.message ||
          'Failed to update doctor'
        );
      } finally {
        savingEdit.value = false;
      }
    }

    async function toggleDoctorHistorySummary(item) {
      if (doctorSummaryOpen.value === item.id) {
        doctorSummaryOpen.value = null;
        return;
      }

      if (!item.patient_id) {
        doctorSummaries.value[item.id] = { error: 'No patient_id on this record.' };
        doctorSummaryOpen.value = item.id;
        return;
      }

      if (!doctorSummaries.value[item.id]) {
        try {
          const headers = auth.headers();
          const r = await axios.get(`/admin/patient/${item.patient_id}/history`, { headers });
          const hist = r.data.history || [];
          const match = hist.find(h => h.id === item.id) || null;
          if (!match) {
            doctorSummaries.value[item.id] = {
              error: 'No treatment recorded for this appointment.'
            };
          } else {
            doctorSummaries.value[item.id] = match;
          }
        } catch (e) {
          doctorSummaries.value[item.id] = {
            error: e.response?.data?.msg || e.message || 'Failed to load summary'
          };
        }
      }

      doctorSummaryOpen.value = item.id;
    }

    async function createDoctor() {
      creatingDoctor.value = true;
      createDocMsg.value = '';
      try {
        const headers = auth.headers();

        const grouped = {};
        for (const s of availabilitySlots.value) {
          if (!grouped[s.date]) grouped[s.date] = [];
          grouped[s.date].push(`${s.start}-${s.end}`);
        }
        const availability = Object.keys(grouped)
          .sort()
          .map(d => ({
            date: d,
            slots: grouped[d]
          }));

        let specialization = null;
        if (newDoctor.department_id) {
          const dep = departmentOptions.value.find(
            x => x.department_id === newDoctor.department_id
          );
          specialization = dep ? dep.department_name : null;
        }

        const payload = {
          username: newDoctor.username,
          email: newDoctor.email || null,
          password: newDoctor.password,
          full_name: newDoctor.full_name || null,
          specialization,
          department_id: newDoctor.department_id || null,
          bio: newDoctor.bio || null,
          availability
        };

        const r = await axios.post('/admin/doctor', payload, { headers });
        createDocMsg.value = 'Doctor created with id ' + r.data.doctor.id;
        doctors.value.push(r.data.doctor);

        newDoctor.username = '';
        newDoctor.full_name = '';
        newDoctor.email = '';
        newDoctor.password = '';
        newDoctor.department_id = null;
        newDoctor.bio = '';
        availabilitySlots.value = [];
      } catch (e) {
        console.error('createDoctor failed', e);
        createDocMsg.value =
          e.response?.data?.msg || e.message || 'Failed to create doctor';
      } finally {
        creatingDoctor.value = false;
      }
    }

    // ===== PATIENT ACTIONS =====
    async function searchPatients() {
      patientLoading.value = true;
      patientError.value = null;
      patientHistory.value = [];
      patientHistoryPatientId.value = null;
      try {
        const headers = auth.headers();
        const r = await axios.get('/admin/search/patients', {
          headers,
          params: { q: patientQuery.value || '' }
        });
        patients.value = r.data.patients || [];
      } catch (e) {
        console.error('searchPatients failed', e);
        patientError.value =
          e.response?.data?.msg || e.message || 'Failed to search patients';
      } finally {
        patientLoading.value = false;
      }
    }

    async function viewPatientHistory(p) {
      try {
        const headers = auth.headers();
        const r = await axios.get(`/admin/patient/${p.id}/history`, { headers });
        patientHistory.value = r.data.history || [];
        patientHistoryPatientId.value = p.id;
      } catch (e) {
        alert(e.response?.data?.msg || e.message || 'Failed to load patient history');
      }
    }

    async function togglePatientStatus(p) {
      const makeInactive = p.is_active;
      const baseName = p.full_name || p.username || `#${p.id}`;
      const patientLabel = `Patient ${baseName}`;
      const confirmText = makeInactive
        ? `Deactivate (blacklist) ${patientLabel}?`
        : `Activate ${patientLabel}?`;
      const ok = confirm(confirmText);
      if (!ok) return;

      try {
        patientBusyId.value = p.id;
        const headers = auth.headers();

        if (makeInactive) {
          await axios.delete(`/admin/patient/${p.id}`, {
            headers,
            params: { hard: false }
          });
          p.is_active = false;
        } else {
          if (!p.user_id) throw new Error('Missing user_id for patient');
          await axios.post(`/admin/user/${p.user_id}/activate`, {}, { headers });
          p.is_active = true;
        }
      } catch (e) {
        alert(
          e.response?.data?.msg ||
          e.message ||
          (makeInactive ? 'Failed to deactivate patient' : 'Failed to activate patient')
        );
      } finally {
        patientBusyId.value = null;
      }
    }

    // ===== AUTH =====
    function logout() {
      auth.clear();
      localStorage.removeItem('hms_role');
      window.location.reload();
    }

    // ===== INITIAL LOAD =====
    onMounted(() => {
      loadDashboard();
      loadDoctors();
      loadAppointments();
      searchPatients();
      loadWeeklyAnalytics();
    });

    return {
      // global / nav
      tab,
      globalError,

      // dashboard
      stats,
      dashLoading,
      dashError,
      departmentOptions,
      departmentName,
      weeklyAnalytics,
      loadWeeklyAnalytics,

      // background jobs
      dailyBusy,
      dailyTaskId,
      dailyError,
      reportYear,
      reportMonth,
      reportBusy,
      reportTaskId,
      reportState,
      reportDownloadPath,
      reportCheckBusy,
      reportError,
      runDailyReminder,
      runMonthlyReport,
      checkMonthlyReport,
      downloadMonthlyReport,

      // appointments
      appointments,
      apptLoading,
      apptError,
      apptStatusFilter,
      apptBusyId,
      apptSummaries,
      apptSummaryOpen,
      loadAppointments,
      toggleAppointmentSummary,
      cancelAppointment,

      // doctors
      doctors,
      docLoading,
      docError,
      docSearch,
      deletingId,
      doctorHistory,
      doctorHistoryDoctorId,
      doctorSummaries,
      doctorSummaryOpen,
      newDoctor,
      creatingDoctor,
      createDocMsg,
      editDoctor,
      savingEdit,
      loadDoctors,
      toggleDoctorStatus,
      viewDoctorHistory,
      startEditDoctor,
      cancelEditDoctor,
      saveEditDoctor,
      createDoctor,
      toggleDoctorHistorySummary,

      // availability
      availabilitySlots,
      availDate,
      availStart,
      availEnd,
      allTimes,
      addAvailabilitySlot,
      removeAvailabilitySlot,

      // patients
      patientQuery,
      patients,
      patientLoading,
      patientError,
      patientHistory,
      patientHistoryPatientId,
      patientBusyId,
      searchPatients,
      viewPatientHistory,
      togglePatientStatus,

      // helpers / auth
      formatStatus,
      logout
    };
  }
};

export { Admin };
