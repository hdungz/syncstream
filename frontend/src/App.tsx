import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./auth/AuthProvider";
import { ProtectedLayout } from "./components/Layout";
import { ConfirmPage, LoginPage, SignupPage } from "./pages/AuthPages";
import { ClassesPage } from "./pages/ClassesPage";
import { ClassPage } from "./pages/ClassPage";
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
          <Route element={<ProtectedLayout />}>
            <Route path="/" element={<ClassesPage />} />
            <Route path="/classes/:id" element={<ClassPage />} />
            <Route path="/sessions/:id" element={<SessionPage />} />
          </Route>
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
