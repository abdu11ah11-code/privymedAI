import { Component, type ReactNode, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { HashRouter, Route, Routes } from "react-router";
import { ApplicationStatus, Apply } from "./Apply";
import { AuthProvider } from "./auth";
import { DatasetDetail, DatasetsPage, FamilyDetail } from "./Datasets";
import { PublicLayout, WorkspaceLayout } from "./layouts";
import { ExploreDatasets, FileLibrary, LibDatasetPage, RequestsPage, SavedPage, UploadWizard } from "./Library";
import * as P from "./pages";
import "./styles.css";

class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (this.state.failed) {
      return (
        <div className="page">
          <div className="error" role="alert">Something went wrong while displaying this page. Reload and try again.</div>
        </div>
      );
    }
    return this.props.children;
  }
}

// Hash routing: neither the static Space nor the FastAPI static mount rewrites deep links.
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ErrorBoundary>
      <AuthProvider>
        <HashRouter>
          <Routes>
            <Route element={<PublicLayout />}>
              <Route index element={<P.Home />} />
              <Route path="demo" element={<P.Demo />} />
              <Route path="datasets" element={<DatasetsPage />} />
              <Route path="datasets/families/:family" element={<FamilyDetail />} />
              <Route path="datasets/:id" element={<DatasetDetail />} />
              <Route path="security" element={<P.Security />} />
              <Route path="docs" element={<P.Docs />} />
              <Route path="legal/:doc" element={<P.Legal />} />
              <Route path="signin" element={<P.SignInPage />} />
              <Route path="apply" element={<Apply />} />
              <Route path="apply/status" element={<ApplicationStatus />} />
              <Route path="*" element={<P.NotFound />} />
            </Route>
            <Route path="workspace" element={<WorkspaceLayout />}>
              <Route index element={<P.Overview />} />
              <Route path="process" element={<P.Process />} />
              <Route path="activity" element={<P.Activity />} />
              <Route path="datasets" element={<DatasetsPage />} />
              <Route path="datasets/families/:family" element={<FamilyDetail />} />
              <Route path="datasets/:id" element={<DatasetDetail />} />
              <Route path="explore" element={<ExploreDatasets />} />
              <Route path="explore/:id" element={<LibDatasetPage />} />
              <Route path="saved" element={<SavedPage />} />
              <Route path="requests" element={<RequestsPage />} />
              <Route path="upload" element={<UploadWizard />} />
              <Route path="files" element={<FileLibrary />} />
              <Route path="reports" element={<P.Reports />} />
              <Route path="audit" element={<P.Audit />} />
              <Route path="users" element={<P.UsersRoles />} />
              <Route path="settings" element={<P.Settings />} />
              <Route path="help" element={<P.Help />} />
            </Route>
          </Routes>
        </HashRouter>
      </AuthProvider>
    </ErrorBoundary>
  </StrictMode>,
);
