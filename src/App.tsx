import { useLayoutEffect } from 'react';
import { AppProvider, useAppState } from './context';
import { FileUploader } from './components/FileUploader';
import { EditorLayout } from './components/EditorLayout';
import type { TreeNode } from './types';

interface AppProps {
  onDocumentChange: (document: TreeNode[] | null) => void;
}

function AppContent({ onDocumentChange }: AppProps) {
  const { state } = useAppState();
  useLayoutEffect(() => onDocumentChange(state.tree), [onDocumentChange, state.tree]);
  
  if (state.tree) {
    return <EditorLayout />;
  }
  
  return <FileUploader />;
}

function App({ onDocumentChange }: AppProps) {
  return (
    <AppProvider>
      <AppContent onDocumentChange={onDocumentChange} />
    </AppProvider>
  );
}

export default App;
