# Sovelluksen kerrosarkkitehtuuri

Tämä dokumentti ei kerro, *mitä* sovellus tekee, vaan *miten* se on jäsennelty: mikä kunkin kerroksen tehtävä on ja miten kerrokset keskustelevat keskenään.

```
HTTP-pyyntö
    │
    ▼
controllers/        ← HTTP-rajapinta, ei tiedä toteutuksesta mitään
    │  (DTO:t, ABC-rajapinta, custom exceptionit)
    ▼
services/           ← liiketoimintalogiikka
    │  (SQLAlchemy Session)
    ▼
SQLAlchemy          ← repository-kerros
    │
    ▼
Tietokanta          ← skeeman hallinta: Alembic
```

Kukin kerros tuntee vain suoraan alapuolellaan olevan kerroksen, ja senkin mahdollisimman kapean rajapinnan kautta.

### Data kulkee alas ja takaisin ylös – ei koskaan sivuttain

Kerros kutsuu vain **alapuolellaan olevaa** kerrosta. Saman kerroksen luokat eivät kutsu toistensa metodeja:

- `ServiceA` ei koskaan kutsu `ServiceB`:tä suoraan.
- repositorio ei kutsu toista repositoriota

```
    alas ja ylös (tämä on oikein)       sivuttain (tämä vääärin)

   controller                          CategoryService ──► UserService
     │    ▲
     ▼    │
   service
     │    ▲
     ▼    │
   SQLAlchemy
```

Jos palvelu tarvitsee dataa, joka kuuluu toiselle palvelulle, se hakee sen itse alemmalta kerrokselta eli SQLAlchemyn `Session`-oliolta, ei toisen palvelun kautta. Jos taas yksi pyyntö tarvitsee kahden palvelun toimintoja, niitä kutsuu ylempi kerros eli controller (tai FastAPI-dependency, kuten `dependencies.py`:n `get_logged_in_user`), ei palvelu toista palvelua. Jos jaettua koodia kahden servicen välillä on paljon, sen sijoittaminen controlleriin ei ole viisasta
koska Controllerin pitää olla vastuussa vain request/responsesyklistä, eikä businesslogiikasta. Tällöin useamman servicen tarvitsema koodi
laitetaan erilliseen tools-pakettiin lisättävään moduulin, jota molemmat servicet käyttävät

Miksi näin:

- **Riippuvuudet pysyvät yksisuuntaisina.** Sivuttaiset kutsut synnyttävät helposti kehäriippuvuuksia (A → B → A) ja kytkevät palvelut toisiinsa.
- **Testattavuus säilyy.** Palvelun testissä riittää antaa sille repository. Toisia palveluita ei tarvitse rakentaa tai korvata fakeilla.
- **Vastuut pysyvät selkeinä.** Jokainen palvelu on itsenäinen ja keskustelee vain oman alapuolisen kerroksensa kanssa.

---

## Migraatiot – Alembic (`alembic/`)

Alembic vastaa tietokannan skeeman muutoksista. Jokainen taulun luonti tai muutos on oma migraatiotiedostonsa hakemistossa `alembic/versions/`, joten skeeman historia on versionhallinnassa ja toistettavissa missä tahansa ympäristössä.

```bash
alembic revision --autogenerate -m "add items table"   # uusi migraatio mallien pohjalta
alembic upgrade head                                   # aja migraatiot tietokantaan
```

Sovelluskoodi ei siis koskaan luo tauluja itse (esim. `Base.metadata.create_all()`), vaan skeema muuttuu ainoastaan migraatioiden kautta.

## Tietomalli – SQLAlchemy-mallit (`models.py`)

SQLAlchemy-mallit kuvaavat sovelluksen tietomallin: taulut, sarakkeet ja taulujen väliset relaatiot. Mallit perivät `db.py`:n `Base`-luokan. Alembic käyttää samoja malleja `--autogenerate`-migraatioiden pohjana, joten tietomalli on määritelty vain yhdessä paikassa.

## Repository-kerros – SQLAlchemy

Erillistä, itse kirjoitettua repository-kerrosta ei tarvita, koska **SQLAlchemyn `Session` on jo repository**. Se tarjoaa valmiiksi kaiken, mitä repository-kerros tyypillisesti tekisi:

- hakemisen (`query(...)`, `get(...)`)
- lisäämisen ja poistamisen (`add(...)`, `delete(...)`)
- transaktionhallinnan (`commit()`, `rollback()`)
- muutosten seurannan (unit of work)

Oman repository-kerroksen lisääminen SQLAlchemyn päälle tarkoittaisi pelkkää läpikutsuvaa koodia ilman lisäarvoa. Siksi palvelut saavat `Session`-olion suoraan ja käyttävät sitä repositoryna:

```python
class CategoryService(ABCCategoryService):
    def __init__(self, _repository: Session):
        self._repository = _repository
```

`Session` luodaan pyyntökohtaisesti `db.py`:n `get_db()`-funktiossa ja suljetaan pyynnön lopuksi.

## Palvelukerros – Services (`services/`)

Palvelukerros sisältää sovelluksen **liiketoimintalogiikan** ja kutsuu repository-kerroksen (SQLAlchemy) metodeja. Täällä päätetään esimerkiksi:

- löytyykö haettu rivi, ja mitä tehdään, jos ei löydy
- saako kategorian poistaa, jos siihen kuuluu vielä tuotteita


### Abstrakti kantaluokka jokaiselle palvelulle

Jokaisella palvelulla on oma abstrakti kantaluokkansa (`abc_*_service.py`), joka määrittelee, mitkä metodit palveluluokan on toteutettava:

```python
class ABCCategoryService(abc.ABC):
    @abc.abstractmethod
    def get_by_id(self, _id: int) -> models.Category: ...
```

Varsinainen toteutus (`CategoryService`) perii kantaluokan. Kantaluokka toimii sopimuksena kerrosten välillä: controller riippuu vain abstraktiosta, ei konkreettisesta toteutuksesta. Tämän ansiosta toteutuksen voi vaihtaa – esimerkiksi testeissä fake-palveluun (`tests/fakes.py`) – ilman, että controlleriin tarvitsee koskea.

### Custom exceptionit (`custom_exceptions/`)

Palveluiden metodit heittävät virhetilanteissa **omia poikkeuksia**:

| Poikkeus                 | Merkitys                                         |
|--------------------------|--------------------------------------------------|
| `NotFoundException`      | haettua resurssia ei ole olemassa                |
| `ConflictException`      | resurssi on jo olemassa (esim. käyttäjänimi)     |
| `BusinessRuleException`  | toimenpide rikkoo liiketoimintasääntöä           |
| `UnauthorizedException`  | tunnistautuminen epäonnistui                     |

Näin controller-kerroksen ei tarvitse tietää, miten alemmat kerrokset on toteutettu. Controllerin ei tarvitse esimerkiksi tarkistaa, palauttiko SQLAlchemy `None`, tai napata `IntegrityError`-poikkeusta – se reagoi vain sovelluksen omiin, toteutuksesta riippumattomiin poikkeuksiin.

## Controller-kerros – Controllers (`controllers/`)

Controllerit ovat sovelluksen HTTP-rajapinta. Niiden vastuulla on ainoastaan:

1. ottaa vastaan HTTP-pyyntö ja validoida syöte (DTO:iden avulla)
2. kutsua palvelukerrosta
3. muuntaa palvelun palauttama tulos vastaus-DTO:ksi
4. muuntaa custom exceptionit HTTP-statuskoodeiksi

```python
@router.get('/{category_id}')
def get_by_id(category_id: int, _service: CategoryServ) -> CategoryDto:
    try:
        return CategoryDto.model_validate(_service.get_by_id(category_id))
    except NotFoundException as error:
        raise HTTPException(status_code=404, detail=str(error))
```

**Controllerit ovat toteutusagnostisia.** Ne eivät tiedä, käytetäänkö tietokantana PostgreSQL:ää, SQLAlchemya vai muistissa olevaa listaa. Controller tuntee vain:

- palvelun abstraktin kantaluokan (esim. `ABCCategoryService`)
- DTO:t
- custom exceptionit

Controllerissa ei siis koskaan importata `Session`-oliota, tehdä kyselyitä tai sijoiteta liiketoimintasääntöjä.

---

## Kerroksia yhdistävät osat

### DTO:t (`dtos/`)

Pydantic-mallit, jotka määrittelevät API:n sisään tulevan ja ulos lähtevän datan muodon. Ne erottavat API:n julkisen rajapinnan tietokantamalleista: kaikkia `models.py`:n kenttiä (esim. salasanan tiivistettä) ei haluta palauttaa asiakkaalle.

### Factoryt (`factories/`)

Factory-funktiot luovat palveluoliot ja antavat niille riippuvuudet (SQLAlchemy `Session`). FastAPI:n `Depends`-mekanismi kutsuu factoryä, ja controller saa valmiin palvelun tyypitettynä abstraktin kantaluokan kautta:

```python
CategoryServ = Annotated[ABCCategoryService, Depends(create_category_service)]
```

Factory on ainoa paikka, jossa abstraktio ja konkreettinen toteutus kytketään toisiinsa.

### Testaus (`tests/`)

Kerrosjako näkyy suoraan testeissä:

- **Controller-testit** korvaavat factoryn `app.dependency_overrides`-sanakirjalla ja käyttävät fake-palvelua. Tietokantaa ei tarvita, koska controller tuntee vain abstraktion.
- **Palvelutestit** testaavat liiketoimintalogiikkaa ja custom exceptionien heittämistä. Repositoryna käytetään muistissa olevaa SQLite-kantaa (`sqlite:///:memory:`).
- **Integraatiotestit** ajavat koko ketjun oikeaa testitietokantaa vasten.
