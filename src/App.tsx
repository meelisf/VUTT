import React, { Suspense } from 'react';
import { createBrowserRouter, RouterProvider } from 'react-router-dom';
import { UserProvider } from './contexts/UserContext';
import { CollectionProvider } from './contexts/CollectionContext';
import { ImageTokenProvider } from './contexts/ImageTokenContext';
import { FeedbackProvider } from './contexts/FeedbackContext';
import { MeilisearchProvider } from './contexts/MeilisearchContext';
import { Loader2 } from 'lucide-react';
import Dashboard from './pages/Dashboard';
import RouteErrorBoundary from './components/RouteErrorBoundary';

import { lazyRetry } from './utils/staleChunk';

// Lazy-loaded lehed (laetakse ainult vajaduse korral)
const Workspace = lazyRetry(() => import('./pages/Workspace'));
const Statistics = lazyRetry(() => import('./pages/Statistics'));
const SearchPage = lazyRetry(() => import('./pages/SearchPage'));
const Register = lazyRetry(() => import('./pages/Register'));
const SetPassword = lazyRetry(() => import('./pages/SetPassword'));
const Admin = lazyRetry(() => import('./pages/Admin'));
const Upload = lazyRetry(() => import('./pages/upload/UploadPage'));
const Review = lazyRetry(() => import('./pages/Review'));
const Notifications = lazyRetry(() => import('./pages/Notifications'));
const Tasks = lazyRetry(() => import('./pages/Tasks'));
const WorkManage = lazyRetry(() => import('./pages/WorkManage'));
const PartRedirect = lazyRetry(() => import('./pages/PartRedirect'));
const ExemplarPage = lazyRetry(() => import('./pages/ExemplarPage'));
const NotFound = lazyRetry(() => import('./pages/NotFound'));
const Settings = lazyRetry(() => import('./pages/Settings'));
const PersonsPage = lazyRetry(() => import('./prosopography/pages/PersonsPage'));
const PersonDetailPage = lazyRetry(() => import('./prosopography/pages/PersonDetailPage'));
const PersonEditPage = lazyRetry(() => import('./prosopography/pages/PersonEditPage'));
const AdminRegistrations = lazyRetry(() => import('./pages/admin/Registrations'));
const AdminUsers = lazyRetry(() => import('./pages/admin/Users'));
const AdminUserDetail = lazyRetry(() => import('./pages/admin/UserDetail'));
const AdminTrash = lazyRetry(() => import('./pages/admin/Trash'));
const AdminAgents = lazyRetry(() => import('./pages/admin/Agents'));
const AdminCollections = lazyRetry(() => import('./pages/admin/CollectionsHub'));
const AdminCollectionDetail = lazyRetry(() => import('./pages/admin/CollectionDetail'));
const AdminMaintenance = lazyRetry(() => import('./pages/admin/Maintenance'));
const AdminPlaces = lazyRetry(() => import('./pages/admin/Places'));
const AdminProsopoRegistries = lazyRetry(() => import('./pages/admin/ProsopoRegistries'));
const AdminWorkSets = lazyRetry(() => import('./pages/admin/WorkSets'));

// Suspense fallback laadimise ajaks
const PageLoader = () => (
  <div className="min-h-screen bg-gray-50 flex items-center justify-center">
    <Loader2 className="w-8 h-8 animate-spin text-primary-600" />
  </div>
);

// Suspense wrapper lazy-loaded lehtede jaoks
const Lazy = ({ children }: { children: React.ReactNode }) => (
  <Suspense fallback={<PageLoader />}>{children}</Suspense>
);

const router = createBrowserRouter([
  {
    path: "/",
    element: <Dashboard />,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/search",
    element: <Lazy><SearchPage /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/stats",
    element: <Lazy><Statistics /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/work/:workId/manage",
    element: <Lazy><WorkManage /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    // Osa püsilink (#526) — lahendab esimese lehe ja suunab töölauale
    path: "/work/:workId/part/:partId",
    element: <Lazy><PartRedirect /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    // Eksemplari vaade (ADR 0079) — enne töölaua marsruuti
    path: "/work/:workId/exemplar/:exemplarId?",
    element: <Lazy><ExemplarPage /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/work/:workId/:pageNum?",
    element: <Lazy><Workspace /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  // Kasutajahalduse route'id
  {
    path: "/register",
    element: <Lazy><Register /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/set-password",
    element: <Lazy><SetPassword /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/admin",
    element: <Lazy><Admin /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/admin/registrations",
    element: <Lazy><AdminRegistrations /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/admin/users",
    element: <Lazy><AdminUsers /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/admin/users/:username",
    element: <Lazy><AdminUserDetail /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/admin/trash",
    element: <Lazy><AdminTrash /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/admin/agents",
    element: <Lazy><AdminAgents /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/admin/collections",
    element: <Lazy><AdminCollections /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/admin/collections/:id",
    element: <Lazy><AdminCollectionDetail /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/admin/maintenance",
    element: <Lazy><AdminMaintenance /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/admin/places",
    element: <Lazy><AdminPlaces /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/admin/prosopo-registries",
    element: <Lazy><AdminProsopoRegistries /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/admin/work-sets",
    element: <Lazy><AdminWorkSets /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/upload",
    element: <Lazy><Upload /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/review",
    element: <Lazy><Review /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/notifications",
    element: <Lazy><Notifications /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/tasks",
    element: <Lazy><Tasks /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/settings",
    element: <Lazy><Settings /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  // Prosopograafia
  {
    path: "/persons",
    element: <Lazy><PersonsPage /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/persons/new",
    element: <Lazy><PersonEditPage /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/persons/:id",
    element: <Lazy><PersonDetailPage /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: "/persons/:id/edit",
    element: <Lazy><PersonEditPage /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
  // 404 - catch-all marsruut (peab olema viimane)
  {
    path: "*",
    element: <Lazy><NotFound /></Lazy>,
    errorElement: <RouteErrorBoundary />,
  },
]);

const App: React.FC = () => {
  return (
    <MeilisearchProvider>
      <UserProvider>
        <ImageTokenProvider>
          <CollectionProvider>
            <FeedbackProvider>
              <RouterProvider router={router} />
            </FeedbackProvider>
          </CollectionProvider>
        </ImageTokenProvider>
      </UserProvider>
    </MeilisearchProvider>
  );
};

export default App;
