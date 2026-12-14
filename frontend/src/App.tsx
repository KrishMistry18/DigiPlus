import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { NocProvider } from "./context/NocContext";
import { CellTopologyPage } from "./pages/CellTopologyPage";
import { IncidentExplorerPage } from "./pages/IncidentExplorerPage";
import { NetworkOverviewPage } from "./pages/NetworkOverviewPage";
import { PipelineHealthPage } from "./pages/PipelineHealthPage";
import { SleepingCellsPage } from "./pages/SleepingCellsPage";
import { ValidationPage } from "./pages/ValidationPage";

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <NocProvider>
        <Layout>
          <Routes>
            <Route path="/" element={<NetworkOverviewPage />} />
            <Route path="/topology" element={<CellTopologyPage />} />
            <Route path="/incidents" element={<IncidentExplorerPage />} />
            <Route path="/sleeping-cells" element={<SleepingCellsPage />} />
            <Route path="/pipeline" element={<PipelineHealthPage />} />
            <Route path="/validation" element={<ValidationPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Layout>
      </NocProvider>
    </BrowserRouter>
  );
};

export default App;

