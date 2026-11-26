import React from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { OverviewPage } from './pages/Overview';
import { IncidentsPage } from './pages/Incidents';
import { IncidentDetailPage } from './pages/IncidentDetail';
import { DemoControlPage } from './pages/DemoControl';
import { LogExplorerPage } from './pages/LogExplorer';
import { TemplatesPage } from './pages/Templates';
import { EvaluationPage } from './pages/Evaluation';
import { SettingsPage } from './pages/Settings';
import { AboutPage } from './pages/About';

export const AppRoutes: React.FC = () => {
  return (
    <Routes>
      <Route path="/" element={<OverviewPage />} />
      <Route path="/incidents" element={<IncidentsPage />} />
      <Route path="/incidents/:id" element={<IncidentDetailPage />} />
      <Route path="/demo" element={<DemoControlPage />} />
      <Route path="/logs" element={<LogExplorerPage />} />
      <Route path="/templates" element={<TemplatesPage />} />
      <Route path="/evaluation" element={<EvaluationPage />} />
      <Route path="/settings" element={<SettingsPage />} />
      <Route path="/about" element={<AboutPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
};
