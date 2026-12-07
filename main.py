import uvicorn

if __name__ == "__main__":
    uvicorn.run("app.controller.endpoints:app", host='localhost', port=8000 )
    
# http://your-ip-address:8000/test

