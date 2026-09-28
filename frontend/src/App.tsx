import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import { ClaimQueuePage } from "./pages/ClaimQueuePage";
import { ClaimDetailPage } from "./pages/ClaimDetailPage";
import { LoginPage } from "./pages/LoginPage";

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { token, isLoading } = useAuth();
  if (isLoading) return <div className="min-h-screen bg-paper p-12 text-center text-slate-500">Checking session…</div>;
  return token ? children : <Navigate to="/login" replace />;
}

export function App() {
  return <Routes><Route path="/login" element={<LoginPage />} /><Route path="/claims" element={<ProtectedRoute><ClaimQueuePage /></ProtectedRoute>} /><Route path="/claims/:claimId" element={<ProtectedRoute><ClaimDetailPage /></ProtectedRoute>} /><Route path="*" element={<Navigate to="/claims" replace />} /></Routes>;
}
