I want to have one job portal.
It will have some functionality.
Easy user registration
User will come with his resume
This will read this resume and based on user details it will extract jobs from some protals.
It will also read all job description and create new resume for all the jobs. It will also show the matching percentage
and user will select those matching jobs and it will create new resume and will apply.
application should be scalable. design should be handling bigger user base.
tech stack should be python fastapi for backend and react for frontend. it will have chache redis and postgres for backend. do use vector db . because we will also use LLM to evaluate resume and jobs.
we will keep adding new features so it should be scalable.
It will extract and run job matching all withouth blocking application. It should run in background. User will have idea it is working some async communication.