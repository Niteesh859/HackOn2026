import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider } from './auth/AuthContext';
import { LoginPage } from './auth/LoginPage';
import { RequireAuth } from './auth/RequireAuth';
import { AppShell } from './components/AppShell';
import { MyRecipesPage } from './features/my-recipes';
import { PublicRecipesPage } from './features/public-recipes';
import { RecipeDetailPage } from './features/recipe';
import { UploadPage } from './features/upload';

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      <Route
        element={
          <RequireAuth>
            <AppShell />
          </RequireAuth>
        }
      >
        <Route path="/" element={<Navigate to="/my-recipes" replace />} />
        <Route path="/my-recipes" element={<MyRecipesPage />} />
        <Route path="/other-recipes" element={<PublicRecipesPage />} />
        <Route path="/upload" element={<UploadPage />} />
        <Route path="/recipes/:id" element={<RecipeDetailPage />} />
      </Route>

      <Route path="*" element={<Navigate to="/my-recipes" replace />} />
    </Routes>
  );
}

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
