"use client";

import React, { createContext, useContext, useEffect, useState } from "react";

// The project (a service in adlc.yaml) every page is showing. null means "All projects".
// Like a React Router param, but kept in localStorage so it survives a reload.
const STORAGE_KEY = "adlc-project";

interface ProjectState {
  project: string | null;
  setProject: (name: string | null) => void;
}

const ProjectContext = createContext<ProjectState>({ project: null, setProject: () => {} });

export function ProjectProvider({ children }: { children: React.ReactNode }) {
  const [project, setState] = useState<string | null>(null);

  useEffect(() => {
    setState(window.localStorage.getItem(STORAGE_KEY));
  }, []);

  const setProject = (name: string | null) => {
    if (name) window.localStorage.setItem(STORAGE_KEY, name);
    else window.localStorage.removeItem(STORAGE_KEY);
    setState(name);
  };

  return (
    <ProjectContext.Provider value={{ project, setProject }}>{children}</ProjectContext.Provider>
  );
}

export function useProject(): ProjectState {
  return useContext(ProjectContext);
}
