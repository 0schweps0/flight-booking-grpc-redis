from app.service import make_server


def main():
    server = make_server()
    server.start()
    print("Flight Service started on port 50051")
    server.wait_for_termination()


if __name__ == "__main__":
    main()