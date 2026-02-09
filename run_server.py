#!/usr/bin/env python
# Simple test server runner
if __name__ == '__main__':
    from app import app
    app.run(debug=False, port=5000, use_reloader=False)
