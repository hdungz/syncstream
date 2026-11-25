import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AssignmentPage } from "./pages/AssignmentPage";
import { AuthProvider } from "./auth/AuthProvider";
import { ProtectedLayout } from "./components/Layout";
import {
  ConfirmPage,
  ForgotPasswordPage,
  LoginPage,
  SignupPage,
} from "./pages/AuthPages";
import { ClassesPage } from "./pages/ClassesPage";
import {
  ClassCalendar,
  ClassSearch,
  ClassHome,
  ClassLayout,
  ClassSessions,
} from "./pages/ClassPage";
import { CalendarPage } from "./pages/CalendarPage";
import { SessionPage } from "./pages/SessionPage";
import { NotFoundPage } from "./pages/NotFoundPage";

export function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignupPage />} />
          <Route path="/confirm" element={<ConfirmPage />} />
          <Route path="/forgot" element={<ForgotPasswordPage />} />
          <Route element={<ProtectedLayout />}>
            <Route path="/" element={<ClassesPage />} />
            <Route path="/calendar" element={<CalendarPage />} />
            <Route path="/classes/:id" element={<ClassLayout />}>
              <Route index element={<ClassHome />} />
              <Route path="sessions" element={<ClassSessions />} />
              <Route path="calendar" element={<ClassCalendar />} />
              <Route path="search" element={<ClassSearch />} />
              <Route path="assignments/:itemId" element={<AssignmentPage />} />
            </Route>
            <Route path="/sessions/:id" element={<SessionPage />} />
          </Route>
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
