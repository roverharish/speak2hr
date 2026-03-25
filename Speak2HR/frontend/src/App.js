import React from 'react';
import { Routes, Route, Navigate, Outlet } from 'react-router-dom';
import { useAuthStore } from './store/authStore';

// Layout
import Layout from './components/Layout/Layout';

// Auth Pages
import Login from './pages/Auth/Login';
import Register from './pages/Auth/Register';
import ForgotPassword from './pages/Auth/ForgotPassword';

// Candidate Pages
import CandidateDashboard from './pages/Candidate/Dashboard';
import InterviewSelection from './pages/Candidate/InterviewSelection';
import AIInterview from './pages/Candidate/AIInterview';
import HRInterviewBooking from './pages/Candidate/HRInterviewBooking';
import Assessments from './pages/Candidate/Assessments';
import MyReports from './pages/Candidate/MyReports';
import Profile from './pages/Candidate/Profile';

// HR Pages
import HRDashboard from './pages/HR/Dashboard';
import CandidateList from './pages/HR/CandidateList';
import CandidateDetails from './pages/HR/CandidateDetails';
import SlotManagement from './pages/HR/SlotManagement';
import Evaluations from './pages/HR/Evaluations';
import VideoCall from './pages/VideoCall';

// Admin Pages
import AdminDashboard from './pages/Admin/Dashboard';
import HRApproval from './pages/Admin/HRApproval';
import UserManagement from './pages/Admin/UserManagement';
import Settings from './pages/Admin/Settings';

const ProtectedRoute = ({ children, allowedRoles }) => {
  const { isAuthenticated, user, logout } = useAuthStore();

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  // Handle corrupted local storage state
  if (!user || !user.role) {
    logout();
    return <Navigate to="/login" replace />;
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    // If authenticated but wrong role, push to their own dashboard
    if (user.role === 'admin') return <Navigate to="/admin/dashboard" replace />;
    if (user.role === 'hr') return <Navigate to="/hr/dashboard" replace />;
    if (user.role === 'candidate') return <Navigate to="/candidate/dashboard" replace />;

    // Safety fallback
    logout();
    return <Navigate to="/login" replace />;
  }

  return children ? children : <Outlet />;
};

const RoleBasedRedirect = () => {
  const { isAuthenticated, user, logout } = useAuthStore();

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  if (!user || !user.role) {
    logout();
    return <Navigate to="/login" replace />;
  }

  if (user.role === 'admin') return <Navigate to="/admin/dashboard" replace />;
  if (user.role === 'hr') return <Navigate to="/hr/dashboard" replace />;
  if (user.role === 'candidate') return <Navigate to="/candidate/dashboard" replace />;

  logout();
  return <Navigate to="/login" replace />;
};

function App() {
  const { isAuthenticated } = useAuthStore();

  return (
    <Routes>
      <Route path="/" element={<RoleBasedRedirect />} />

      {/* Public Routes */}
      <Route path="/login" element={isAuthenticated ? <RoleBasedRedirect /> : <Login />} />
      <Route path="/register" element={isAuthenticated ? <RoleBasedRedirect /> : <Register />} />
      <Route path="/forgot-password" element={isAuthenticated ? <RoleBasedRedirect /> : <ForgotPassword />} />

      {/* Candidate Routes */}
      <Route
        path="/candidate"
        element={
          <ProtectedRoute allowedRoles={['candidate']}>
            <Layout userType="candidate" />
          </ProtectedRoute>
        }
      >
        <Route index element={<Navigate to="dashboard" replace />} />
        <Route path="dashboard" element={<CandidateDashboard />} />
        <Route path="interview-selection" element={<InterviewSelection />} />
        <Route path="ai-interview" element={<AIInterview />} />
        <Route path="hr-interview-booking" element={<HRInterviewBooking />} />
        <Route path="assessments" element={<Assessments />} />
        <Route path="reports" element={<MyReports />} />
        <Route path="profile" element={<Profile />} />
      </Route>

      {/* HR Routes */}
      <Route
        path="/hr"
        element={
          <ProtectedRoute allowedRoles={['hr']}>
            <Layout userType="hr" />
          </ProtectedRoute>
        }
      >
        <Route index element={<Navigate to="dashboard" replace />} />
        <Route path="dashboard" element={<HRDashboard />} />
        <Route path="candidates" element={<CandidateList />} />
        <Route path="candidates/:id" element={<CandidateDetails />} />
        <Route path="slots" element={<SlotManagement />} />
        <Route path="evaluations" element={<Evaluations />} />
      </Route>

      {/* Admin Routes */}
      <Route
        path="/admin"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <Layout userType="admin" />
          </ProtectedRoute>
        }
      >
        <Route index element={<Navigate to="dashboard" replace />} />
        <Route path="dashboard" element={<AdminDashboard />} />
        <Route path="hr-approval" element={<HRApproval />} />
        <Route path="users" element={<UserManagement />} />
        <Route path="settings" element={<Settings />} />
      </Route>

      {/* Video Call Route */}
      <Route
        path="/video-call/:roomId"
        element={
          <ProtectedRoute allowedRoles={['hr', 'candidate']}>
            <VideoCall />
          </ProtectedRoute>
        }
      />

      {/* 404 Route */}
      <Route path="*" element={<RoleBasedRedirect />} />
    </Routes>
  );
}

export default App;
