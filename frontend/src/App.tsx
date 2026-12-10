import { Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import Dashboard from "./pages/Dashboard";
import DatasetPage from "./pages/DatasetPage";
import HistoryPage from "./pages/HistoryPage";
import ProgressPage from "./pages/ProgressPage";
import ReportPage from "./pages/ReportPage";
import SettingsPage from "./pages/SettingsPage";
import VideoPage from "./pages/VideoPage";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="video/nuevo" element={<VideoPage />} />
        <Route path="video/:id" element={<VideoPage />} />
        <Route path="analisis/:id" element={<ProgressPage />} />
        <Route path="informe/:id" element={<ReportPage />} />
        <Route path="historial" element={<HistoryPage />} />
        <Route path="dataset" element={<DatasetPage />} />
        <Route path="ajustes" element={<SettingsPage />} />
      </Route>
    </Routes>
  );
}
