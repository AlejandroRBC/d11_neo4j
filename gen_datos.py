import datetime
import random
from neo4j import GraphDatabase
from faker import Faker

# Configuración de conexión (Ajusta según tu RedCorp)
uri = "neo4j://localhost:7687"
auth = ("neo4j", "12345678") #
driver = GraphDatabase.driver(uri, auth=auth)

fake = Faker()

def generate_redcorp_data():
    with driver.session() as session:
        # 1. Limpiar base de datos (Opcional, cuidado con esto)
        print("Limpiando base de datos...")
        session.run("MATCH (n) DETACH DELETE n")

        # 2. Crear 20 Usuarios (Nodos)
        usernames = [fake.user_name() for _ in range(20)]
        print(f"Generando {len(usernames)} usuarios...")
        for user in usernames:
            session.run("""
                CREATE (:User {username: $u, created_at: $t})
            """, u=user, t=fake.date_time_between(start_date='-30d').strftime("%Y-%m-%d %H:%M:%S"))

        # 3. Crear 40 Posts (Nodos + Relación :CREATED)
        print("Generando posts...")
        post_ids = []
        for _ in range(40):
            author = random.choice(usernames)
            content = fake.sentence(nb_words=12)
            timestamp = fake.date_time_between(start_date='-15d').strftime("%Y-%m-%d %H:%M:%S")
            
            result = session.run("""
                MATCH (u:User {username: $author})
                CREATE (u)-[:CREATED]->(p:Post {content: $content, timestamp: $t})
                RETURN id(p) as id
            """, author=author, content=content, t=timestamp)
            post_ids.append(result.single()["id"])

        # 4. Crear 100 Relaciones :FOLLOWS (Grafo de interés)
        print("Estableciendo conexiones entre usuarios...")
        for _ in range(100):
            u1, u2 = random.sample(usernames, 2)
            session.run("""
                MATCH (a:User {username: $u1}), (b:User {username: $u2})
                MERGE (a)-[:FOLLOWS]->(b)
            """, u1=u1, u2=u2)

        # 5. Crear 80 Relaciones :LIKES
        print("Generando interacciones (Likes)...")
        for _ in range(80):
            user = random.choice(usernames)
            post_id = random.choice(post_ids)
            session.run("""
                MATCH (u:User {username: $u}), (p:Post)
                WHERE id(p) = $pid
                MERGE (u)-[:LIKES]->(p)
            """, u=user, pid=post_id)

        # 6. Crear 30 Comentarios (Nodos + Relaciones :WROTE y :ON_POST)
        print("Generando hilos de conversación...")
        for _ in range(30):
            user = random.choice(usernames)
            post_id = random.choice(post_ids)
            text = fake.text(max_nb_chars=50)
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            session.run("""
                MATCH (u:User {username: $u}), (p:Post)
                WHERE id(p) = $pid
                CREATE (c:Comment {text: $txt, timestamp: $t})
                CREATE (u)-[:WROTE]->(c)-[:ON_POST]->(p)
            """, u=user, pid=post_id, txt=text, t=timestamp)

    print("✅ ¡RedCorp ha sido poblada con éxito!")

if __name__ == "__main__":
    generate_redcorp_data()
    driver.close()