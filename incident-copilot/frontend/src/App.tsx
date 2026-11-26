import React, { useState } from 'react';
import { Sidebar } from './components/Sidebar';
import { TopBar } from './components/TopBar';
import { OpenIncidentBanner } from './components/OpenIncidentBanner';
import { ErrorBoundary } from './components/ErrorBoundary';
import { AppRoutes } from './routes';

export const App: React.FC = () => {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [isLight, setIsLight] = useState(false);

  const toggleTheme = () => {
    setIsLight(!isLight);
    document.documentElement.classList.toggle('light', !isLight);
  };

  return (
    <div className={`flex h-screen bg-bg text-text overflow-hidden font-sans ${isLight ? 'theme-light' : ''}`}>
      {/* Sidebar Navigation */}
      <Sidebar isOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} />

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        {/* Fixed Top Bar */}
        <TopBar
          onToggleSidebar={() => setSidebarOpen(!sidebarOpen)}
          isLight={isLight}
          onToggleTheme={toggleTheme}
        />

        {/* Global Alert Banner for Active Incidents */}
        <OpenIncidentBanner />

        {/* Scrollable Page Body */}
        <main className="flex-1 overflow-y-auto p-4 sm:p-6 lg:p-8">
          <div className="max-w-7xl mx-auto">
            <ErrorBoundary>
              <AppRoutes />
            </ErrorBoundary>
          </div>
        </main>
      </div>
    </div>
  );
};

export default App;
