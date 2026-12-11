# Building Management API Take Home Test

## Specification

You have been provided a JSON file which will act as the raw input for a building model.
Create a Python web service using any framework of your preference.
This service should be able to ingest the JSON file and provide an API which we can use to manage the building model.

> Using LLMs are a part of our day-to-day work. 
> 
> So we do expect and encourage you to use them, especially since we are asking you for your own time here.
> 
> However, we do expect you to explain the decisions made in your submission.

It should be noted that we are **not looking for a complete solution**.
We want to see:
- How you would break down this sort of problem.
- Your approach to system design.
- Can you identify gaps and areas of improvement

---

### Core Requirements

#### Building Data Model

Design and implement an abstract data representation for a building with the following structure:

- **Building** – Contains a name and multiple floors
- **Floor** – A floor has a level number and consists of a list of rooms
- **Room** – A room consists of the following elements:
  - The name of the room
  - Door(s) that connect a room to an adjacent room
  - List of adjacent rooms

#### API Endpoints

Design and implement a RESTful API for:

**CRUD Operations**

- Create new buildings
- Retrieve data for buildings
- Update data associated with a given building
- Archive a building 

**Door Management**

- Add a door between two rooms

#### Health Endpoint

Provide a `/health` endpoint for your service that returns the current status of the service.

---

## Deliverables

**Repository**

Create a git repository in a version control system of your choice with your project including a README file.

> We use GitHub at AECOM AI for Engineering.

**Test Suite**

Include a test suite for your application.

**Reproducibility**

Make sure your solution is reproducible.

**Docker**

Dockerize your application.

**Tech Stack Justification**

In your README, describe why you chose your tech stack. 
Tell us where you'd want to take this project if you had more time.

---

## Bonus

**Test Coverage** 

Provide a test coverage report for your tests.

**Performance** 

Ensure your service is performant under load.

**API Documentation** 

Provide API documentation for your users.

---

## Expectation

We do not expect you to provide a complete solution.
If there are parts that you feel are incomplete, 
then it is perfectly acceptable to document that and tell us what you would do if you had more time. 
