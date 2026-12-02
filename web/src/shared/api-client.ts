// Generated from docs/04-api-contract.yaml.
import axios, { type AxiosRequestConfig } from "axios";

export const endpoints = {
  "login": {
    "method": "post",
    "path": "/api/v1/auth/login"
  },
  "logout": {
    "method": "post",
    "path": "/api/v1/auth/logout"
  },
  "getMe": {
    "method": "get",
    "path": "/api/v1/auth/me"
  },
  "updateMyContact": {
    "method": "patch",
    "path": "/api/v1/auth/me/contact"
  },
  "changePassword": {
    "method": "post",
    "path": "/api/v1/auth/change-password"
  },
  "issueChatToken": {
    "method": "post",
    "path": "/api/v1/auth/chat-token"
  },
  "listUsers": {
    "method": "get",
    "path": "/api/v1/admin/users"
  },
  "createUser": {
    "method": "post",
    "path": "/api/v1/admin/users"
  },
  "updateUser": {
    "method": "patch",
    "path": "/api/v1/admin/users/{user_id}"
  },
  "resetUserPassword": {
    "method": "post",
    "path": "/api/v1/admin/users/{user_id}/reset-password"
  },
  "listOrganizations": {
    "method": "get",
    "path": "/api/v1/admin/organizations"
  },
  "createOrganization": {
    "method": "post",
    "path": "/api/v1/admin/organizations"
  },
  "updateOrganization": {
    "method": "patch",
    "path": "/api/v1/admin/organizations/{org_id}"
  },
  "getChatUsage": {
    "method": "get",
    "path": "/api/v1/admin/chat/usage"
  },
  "getChatQuotaImpact": {
    "method": "get",
    "path": "/api/v1/admin/chat/limits/impact"
  },
  "resetAllChatQuotas": {
    "method": "post",
    "path": "/api/v1/admin/chat/limits/reset-all"
  },
  "getAnswerCacheStats": {
    "method": "get",
    "path": "/api/v1/admin/ai-answer-cache/stats"
  },
  "invalidateAnswerCacheScope": {
    "method": "delete",
    "path": "/api/v1/admin/ai-answer-cache"
  },
  "invalidateAnswerCacheEntry": {
    "method": "delete",
    "path": "/api/v1/admin/ai-answer-cache/{cache_key}"
  },
  "listAnswerFeedback": {
    "method": "get",
    "path": "/api/v1/admin/ai/quality/feedback"
  },
  "updateAnswerFeedback": {
    "method": "patch",
    "path": "/api/v1/admin/ai/quality/feedback/{feedback_id}"
  },
  "getConversationQualityMetrics": {
    "method": "get",
    "path": "/api/v1/admin/ai/quality/metrics"
  },
  "listAuditLogs": {
    "method": "get",
    "path": "/api/v1/admin/audit-logs"
  },
  "listCourses": {
    "method": "get",
    "path": "/api/v1/courses"
  },
  "getCourse": {
    "method": "get",
    "path": "/api/v1/courses/{course_id}"
  },
  "createCourse": {
    "method": "post",
    "path": "/api/v1/admin/courses"
  },
  "updateCourse": {
    "method": "patch",
    "path": "/api/v1/admin/courses/{course_id}"
  },
  "deleteCourse": {
    "method": "delete",
    "path": "/api/v1/admin/courses/{course_id}"
  },
  "listEvents": {
    "method": "get",
    "path": "/api/v1/events"
  },
  "getEvent": {
    "method": "get",
    "path": "/api/v1/events/{event_id}"
  },
  "listEventRegistrations": {
    "method": "get",
    "path": "/api/v1/events/{event_id}/registrations"
  },
  "registerForEvent": {
    "method": "post",
    "path": "/api/v1/events/{event_id}/registrations"
  },
  "getEventCheckinInfo": {
    "method": "get",
    "path": "/api/v1/events/{event_id}/checkin"
  },
  "checkInEvent": {
    "method": "post",
    "path": "/api/v1/events/{event_id}/checkin"
  },
  "updateRegistration": {
    "method": "patch",
    "path": "/api/v1/registrations/{registration_id}"
  },
  "createEvent": {
    "method": "post",
    "path": "/api/v1/admin/events"
  },
  "updateEvent": {
    "method": "patch",
    "path": "/api/v1/admin/events/{event_id}"
  },
  "getEventCheckin": {
    "method": "get",
    "path": "/api/v1/admin/events/{event_id}/checkin"
  },
  "updateEventCheckin": {
    "method": "post",
    "path": "/api/v1/admin/events/{event_id}/checkin"
  },
  "listLeads": {
    "method": "get",
    "path": "/api/v1/leads"
  },
  "createLead": {
    "method": "post",
    "path": "/api/v1/leads"
  },
  "getLead": {
    "method": "get",
    "path": "/api/v1/leads/{lead_id}"
  },
  "updateLead": {
    "method": "patch",
    "path": "/api/v1/leads/{lead_id}"
  },
  "claimLead": {
    "method": "post",
    "path": "/api/v1/leads/{lead_id}/claim"
  },
  "releaseLead": {
    "method": "post",
    "path": "/api/v1/leads/{lead_id}/release"
  },
  "convertLeadToStudent": {
    "method": "post",
    "path": "/api/v1/leads/{lead_id}/convert-to-student"
  },
  "addFollowUp": {
    "method": "post",
    "path": "/api/v1/leads/{lead_id}/follow-ups"
  },
  "startLeadCommunication": {
    "method": "post",
    "path": "/api/v1/leads/{lead_id}/start-communication"
  },
  "listLeadContracts": {
    "method": "get",
    "path": "/api/v1/leads/{lead_id}/contracts"
  },
  "submitLeadContract": {
    "method": "post",
    "path": "/api/v1/leads/{lead_id}/contracts"
  },
  "reviewLeadContract": {
    "method": "post",
    "path": "/api/v1/leads/{lead_id}/contracts/{contract_id}/review"
  },
  "listPendingContracts": {
    "method": "get",
    "path": "/api/v1/contracts/pending"
  },
  "draftLeadStudent": {
    "method": "post",
    "path": "/api/v1/leads/{lead_id}/student-draft"
  },
  "uploadFile": {
    "method": "post",
    "path": "/api/v1/files"
  },
  "downloadFile": {
    "method": "get",
    "path": "/api/v1/files/{file_id}"
  },
  "getLeadProfile": {
    "method": "get",
    "path": "/api/v1/leads/{lead_id}/profile"
  },
  "evaluateProfile": {
    "method": "post",
    "path": "/api/v1/profiles/evaluate"
  },
  "listProfiles": {
    "method": "get",
    "path": "/api/v1/profiles"
  },
  "getProfile": {
    "method": "get",
    "path": "/api/v1/profiles/{profile_id}"
  },
  "createDailyReport": {
    "method": "post",
    "path": "/api/v1/daily-reports"
  },
  "listDailyReports": {
    "method": "get",
    "path": "/api/v1/daily-reports"
  },
  "getDailyReportSummary": {
    "method": "get",
    "path": "/api/v1/daily-reports/summary"
  },
  "getDailyReport": {
    "method": "get",
    "path": "/api/v1/daily-reports/{report_id}"
  },
  "updateDailyReport": {
    "method": "patch",
    "path": "/api/v1/daily-reports/{report_id}"
  },
  "reopenDailyReport": {
    "method": "post",
    "path": "/api/v1/daily-reports/{report_id}/reopen"
  },
  "listDailyReportHistory": {
    "method": "get",
    "path": "/api/v1/daily-reports/{report_id}/history"
  },
  "generateReport": {
    "method": "post",
    "path": "/api/v1/reports"
  },
  "listReports": {
    "method": "get",
    "path": "/api/v1/reports"
  },
  "getReport": {
    "method": "get",
    "path": "/api/v1/reports/{report_id}"
  },
  "getMyStudentInfo": {
    "method": "get",
    "path": "/api/v1/students/me"
  },
  "listStudents": {
    "method": "get",
    "path": "/api/v1/students"
  },
  "getStudentProfile": {
    "method": "get",
    "path": "/api/v1/students/{student_id}"
  },
  "updateStudentProfile": {
    "method": "patch",
    "path": "/api/v1/students/{student_id}"
  },
  "transferStudent": {
    "method": "post",
    "path": "/api/v1/students/{student_id}/transfer"
  },
  "listMyDeadlines": {
    "method": "get",
    "path": "/api/v1/students/me/deadlines"
  },
  "listMyProgress": {
    "method": "get",
    "path": "/api/v1/students/me/progress"
  },
  "listMyScores": {
    "method": "get",
    "path": "/api/v1/students/me/scores"
  },
  "listMyEventRegistrations": {
    "method": "get",
    "path": "/api/v1/students/me/event-registrations"
  },
  "listStudentScores": {
    "method": "get",
    "path": "/api/v1/students/{student_id}/scores"
  },
  "createStudentScore": {
    "method": "post",
    "path": "/api/v1/students/{student_id}/scores"
  },
  "updateStudentScore": {
    "method": "patch",
    "path": "/api/v1/scores/{score_id}"
  },
  "createLeaveRequest": {
    "method": "post",
    "path": "/api/v1/leave-requests"
  },
  "listLeaveRequests": {
    "method": "get",
    "path": "/api/v1/leave-requests"
  },
  "decideLeaveRequest": {
    "method": "post",
    "path": "/api/v1/leave-requests/{request_id}/decision"
  },
  "createFeedbackTicket": {
    "method": "post",
    "path": "/api/v1/feedback-tickets"
  },
  "listFeedbackTickets": {
    "method": "get",
    "path": "/api/v1/feedback-tickets"
  },
  "getFeedbackTicket": {
    "method": "get",
    "path": "/api/v1/feedback-tickets/{ticket_id}"
  },
  "updateFeedbackTicket": {
    "method": "patch",
    "path": "/api/v1/feedback-tickets/{ticket_id}"
  },
  "resolveFeedbackTicket": {
    "method": "post",
    "path": "/api/v1/feedback-tickets/{ticket_id}/resolve"
  },
  "rateFeedbackTicket": {
    "method": "post",
    "path": "/api/v1/feedback-tickets/{ticket_id}/satisfaction"
  },
  "listPsychAlerts": {
    "method": "get",
    "path": "/api/v1/psych/alerts"
  },
  "updatePsychAlert": {
    "method": "patch",
    "path": "/api/v1/psych/alerts/{alert_id}"
  },
  "getPsychProfile": {
    "method": "get",
    "path": "/api/v1/students/{student_id}/psych-profile"
  },
  "listTodos": {
    "method": "get",
    "path": "/api/v1/todos"
  },
  "updateTodo": {
    "method": "patch",
    "path": "/api/v1/todos/{todo_id}"
  },
  "listNotifications": {
    "method": "get",
    "path": "/api/v1/notifications"
  },
  "readNotification": {
    "method": "patch",
    "path": "/api/v1/notifications/{notification_id}/read"
  },
  "getOrgTree": {
    "method": "get",
    "path": "/api/v1/org"
  },
  "listQueryTemplates": {
    "method": "get",
    "path": "/api/v1/query/templates"
  },
  "runQuery": {
    "method": "post",
    "path": "/api/v1/query/run"
  },
  "listStudentProgress": {
    "method": "get",
    "path": "/api/v1/students/{student_id}/progress"
  },
  "createStudentProgress": {
    "method": "post",
    "path": "/api/v1/students/{student_id}/progress"
  },
  "updateStudentProgress": {
    "method": "patch",
    "path": "/api/v1/progress/{progress_id}"
  },
  "acknowledgeMyProgress": {
    "method": "post",
    "path": "/api/v1/students/me/progress/{progress_id}/acknowledge"
  },
  "listStudentDeadlines": {
    "method": "get",
    "path": "/api/v1/students/{student_id}/deadlines"
  },
  "createStudentDeadline": {
    "method": "post",
    "path": "/api/v1/students/{student_id}/deadlines"
  },
  "createGeneralDeadline": {
    "method": "post",
    "path": "/api/v1/deadlines/general"
  },
  "getDeadlineOverview": {
    "method": "get",
    "path": "/api/v1/deadlines/overview"
  },
  "updateStudentDeadline": {
    "method": "patch",
    "path": "/api/v1/deadlines/{deadline_id}"
  },
  "completeStudentDeadline": {
    "method": "post",
    "path": "/api/v1/students/{student_id}/deadlines/{deadline_id}/complete"
  },
  "listMyMaterials": {
    "method": "get",
    "path": "/api/v1/students/me/materials"
  },
  "listStudentMaterials": {
    "method": "get",
    "path": "/api/v1/students/{student_id}/materials"
  },
  "createStudentMaterial": {
    "method": "post",
    "path": "/api/v1/students/{student_id}/materials"
  },
  "getMaterialOverview": {
    "method": "get",
    "path": "/api/v1/materials/overview"
  },
  "updateMaterial": {
    "method": "patch",
    "path": "/api/v1/materials/{material_id}"
  },
  "deleteMaterial": {
    "method": "delete",
    "path": "/api/v1/materials/{material_id}"
  },
  "voidMaterial": {
    "method": "post",
    "path": "/api/v1/materials/{material_id}/void"
  },
  "reviewMaterial": {
    "method": "post",
    "path": "/api/v1/materials/{material_id}/review"
  },
  "uploadMaterialFile": {
    "method": "post",
    "path": "/api/v1/materials/{material_id}/upload"
  },
  "downloadMaterialFile": {
    "method": "get",
    "path": "/api/v1/materials/{material_id}/file"
  },
  "listMaterialTemplates": {
    "method": "get",
    "path": "/api/v1/material-templates"
  },
  "createMaterialTemplate": {
    "method": "post",
    "path": "/api/v1/material-templates"
  },
  "extractMaterialTemplate": {
    "method": "post",
    "path": "/api/v1/material-templates/extract"
  },
  "getMaterialTemplate": {
    "method": "get",
    "path": "/api/v1/material-templates/{template_id}"
  },
  "updateMaterialTemplate": {
    "method": "patch",
    "path": "/api/v1/material-templates/{template_id}"
  },
  "deleteMaterialTemplate": {
    "method": "delete",
    "path": "/api/v1/material-templates/{template_id}"
  },
  "applyMaterialTemplate": {
    "method": "post",
    "path": "/api/v1/material-templates/{template_id}/apply"
  },
  "listDeadlineTemplates": {
    "method": "get",
    "path": "/api/v1/deadline-templates"
  },
  "createDeadlineTemplate": {
    "method": "post",
    "path": "/api/v1/deadline-templates"
  },
  "extractDeadlineTemplate": {
    "method": "post",
    "path": "/api/v1/deadline-templates/extract"
  },
  "getDeadlineTemplate": {
    "method": "get",
    "path": "/api/v1/deadline-templates/{template_id}"
  },
  "updateDeadlineTemplate": {
    "method": "patch",
    "path": "/api/v1/deadline-templates/{template_id}"
  },
  "deleteDeadlineTemplate": {
    "method": "delete",
    "path": "/api/v1/deadline-templates/{template_id}"
  },
  "applyDeadlineTemplate": {
    "method": "post",
    "path": "/api/v1/deadline-templates/{template_id}/apply"
  }
} as const;

export const api = axios.create();

export function request<T = unknown>(
  operation: keyof typeof endpoints,
  options: AxiosRequestConfig & { path?: Record<string, string | number> } = {},
) {
  const { path, ...config } = options;
  const endpoint = endpoints[operation];
  const url = endpoint.path.replace(/\{([^}]+)\}/g, (_, key: string) => {
    if (path?.[key] == null) throw new Error("Missing path parameter: " + key);
    return encodeURIComponent(String(path[key]));
  });
  return api.request<T>({ ...config, method: endpoint.method, url });
}
