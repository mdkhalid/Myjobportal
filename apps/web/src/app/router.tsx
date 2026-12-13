import { createBrowserRouter } from "react-router-dom";

import { LoginPage, SignupPage } from "../features/auth/AuthPages";
import { HomePage } from "./HomePage";
import { Layout } from "./Layout";

export const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: <HomePage /> },
      { path: "/login", element: <LoginPage /> },
      { path: "/signup", element: <SignupPage /> },
    ],
  },
]);
