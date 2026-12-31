# Browser TypeScript

Edit the TypeScript files here. Run this from the repository root to regenerate
the browser modules, then commit both source and output.

```sh
npm ci --prefix scripts/frontend --ignore-scripts
npm run build --prefix scripts/frontend
```

The app serves the checked-in ES modules directly. Node and TypeScript are
only needed to rebuild them. No frontend dependencies are installed in the
served directory.
