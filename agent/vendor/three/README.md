This is an offline subset of Three.js 0.188.0 (MIT, see LICENSE), bundled without application code.
To rebuild in a clean temporary directory, copy entry.js there and run

    npm pack --ignore-scripts three@0.188.0
    tar -xf three-0.188.0.tgz package/LICENSE package/build/three.core.js package/build/three.module.js
    npm exec --yes --ignore-scripts --package=esbuild@0.28.2 -- esbuild entry.js --bundle --minify --global-name=THREE --outfile=three.min.js

Copy three.min.js and package/LICENSE back to this directory. No npm or CDN access is used at runtime.
