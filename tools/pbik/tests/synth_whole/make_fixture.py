"""Writes model.tmdl: a made-up whole-model TMDL script (database > model > tables, one tab per level) for the v1.13.5
made-up-model tests. Everything in it is invented: no real names, IDs, values or sources.

    python tools\\pbik\\tests\\synth_whole\\make_fixture.py

The source below uses two spaces per level; the file gets one tab per level, as a script export has.
"""
import pathlib, re

SRC = r"""
createOrReplace

  database 'Made Up Health'
    compatibilityLevel: 1604

    model Model
      culture: en-US
      defaultPowerBIDataSourceVersion: powerBI_V3

      table Claims
        lineageTag: 00000000-0000-4000-8000-0000000000a1

        column ClaimID
          dataType: int64
          summarizeBy: none
          sourceColumn: ClaimID

        column MemberKey
          dataType: int64
          summarizeBy: none
          sourceColumn: MemberKey

        column ServiceDateKey
          dataType: int64
          summarizeBy: none
          sourceColumn: ServiceDateKey

        column PaidDateKey
          dataType: int64
          summarizeBy: none
          sourceColumn: PaidDateKey

        column 'Claim Type'
          dataType: string
          sourceColumn: Claim Type

        column 'Paid Amount'
          dataType: decimal
          formatString: $#,0.00
          sourceColumn: Paid Amount

        column 'Allowed Amount'
          dataType: decimal
          sourceColumn: Allowed Amount

        column 'Readmit Flag'
          dataType: string
          sourceColumn: Readmit Flag

        /// Build note: a band from two columns [Paid Amount] and [Claim Type], not a field list
        column 'Cost Band' =
            VAR amt = Claims[Paid Amount]
            RETURN
              IF ( Claims[Claim Type] = "Drug" && amt > 500, "High drug",
                IF ( amt > 500, "High", "Standard" ) )
          dataType: string
          summarizeBy: none

        partition Claims = m
          mode: import
          source =
              let
                  Source = Sql.Database("db.example.invalid", "made_up")
              in
                  Source

      table Members
        lineageTag: 00000000-0000-4000-8000-0000000000a2

        column MemberKey
          dataType: int64
          summarizeBy: none
          sourceColumn: MemberKey

        column GenderKey
          dataType: int64
          summarizeBy: none
          sourceColumn: GenderKey

        column AgeBandID
          dataType: int64
          summarizeBy: none
          sourceColumn: AgeBandID

        column Relationship
          dataType: string
          sourceColumn: Relationship

        partition Members = m
          mode: import
          source =
              let
                  Source = Sql.Database("db.example.invalid", "made_up")
              in
                  Source

      table Gender
        lineageTag: 00000000-0000-4000-8000-0000000000a3

        column GenderKey
          dataType: int64
          summarizeBy: none
          sourceColumn: GenderKey

        column Gender
          dataType: string
          sourceColumn: Gender

        partition Gender = m
          mode: import
          source =
              let
                  Source = Sql.Database("db.example.invalid", "made_up")
              in
                  Source

      table 'Age Band'
        lineageTag: 00000000-0000-4000-8000-0000000000a4

        column AgeBandID
          dataType: int64
          summarizeBy: none
          sourceColumn: AgeBandID

        column 'Age Band'
          dataType: string
          sourceColumn: Age Band
          sortByColumn: AgeBandID

        partition 'Age Band' = m
          mode: import
          source =
              let
                  Source = Sql.Database("db.example.invalid", "made_up")
              in
                  Source

      table 'Member Group'
        lineageTag: 00000000-0000-4000-8000-0000000000a5

        column MemberKey
          dataType: int64
          summarizeBy: none
          sourceColumn: MemberKey

        column GroupKey
          dataType: int64
          summarizeBy: none
          sourceColumn: GroupKey

        partition 'Member Group' = m
          mode: import
          source =
              let
                  Source = Sql.Database("db.example.invalid", "made_up")
              in
                  Source

      table Groups
        lineageTag: 00000000-0000-4000-8000-0000000000a6

        column GroupKey
          dataType: int64
          summarizeBy: none
          sourceColumn: GroupKey

        column 'Group Label'
          dataType: string
          sourceColumn: Group Label

        partition Groups = m
          mode: import
          source =
              let
                  Source = Sql.Database("db.example.invalid", "made_up")
              in
                  Source

      table Date
        lineageTag: 00000000-0000-4000-8000-0000000000a7
        dataCategory: Time

        column DateKey
          dataType: int64
          summarizeBy: none
          sourceColumn: DateKey

        column Date
          dataType: dateTime
          sourceColumn: Date

        column Year
          dataType: int64
          summarizeBy: none
          sourceColumn: Year

        column 'Month Number'
          dataType: int64
          summarizeBy: none
          sourceColumn: Month Number

        column Month
          dataType: string
          sourceColumn: Month
          sortByColumn: 'Month Number'

        partition Date = m
          mode: import
          source =
              let
                  Source = Sql.Database("db.example.invalid", "made_up")
              in
                  Source

      table 'Report Years'
        lineageTag: 00000000-0000-4000-8000-0000000000a8

        column Year
          isNameInferred
          sourceColumn: [Value]

        partition 'Report Years' = calculated
          mode: import
          source = GENERATESERIES ( YEAR ( TODAY () ) - 4, YEAR ( TODAY () ), 1 )

      table 'Amount Headers'
        lineageTag: 00000000-0000-4000-8000-0000000000a9

        column Header
          dataType: string
          sourceColumn: [Header]

        column 'Header Order'
          dataType: int64
          sourceColumn: [Header Order]

        partition 'Amount Headers' = calculated
          mode: import
          source =
              DATATABLE (
                "Header", STRING,
                "Header Order", INTEGER,
                { { "Paid", 1 }, { "Allowed", 2 } }
              )

      table 'Claim Types'
        lineageTag: 00000000-0000-4000-8000-0000000000aa

        column 'Claim Type'
          isNameInferred
          sourceColumn: [Claim Type]

        partition 'Claim Types' = calculated
          mode: import
          source = DISTINCT ( SELECTCOLUMNS ( Claims, "Claim Type", Claims[Claim Type] ) )

      table Provider
        lineageTag: 00000000-0000-4000-8000-0000000000ab

        column ProviderKey
          dataType: int64
          sourceColumn: ProviderKey

        partition Provider = m
          mode: import
          source =
              let
                  Source = Sql.Database("db.example.invalid", "made_up")
              in
                  Source

      table _Measures
        lineageTag: 00000000-0000-4000-8000-0000000000ac

        measure 'Total Paid' = SUM ( Claims[Paid Amount] )
          formatString: $#,0

        measure 'Drug Paid' = CALCULATE ( [Total Paid], Claims[Claim Type] = "Drug" )

        measure 'Female Members' = CALCULATE ( DISTINCTCOUNT ( Members[MemberKey] ), Gender[Gender] = "Female" )

        measure 'Readmit Rate' =
            DIVIDE (
              CALCULATE ( COUNTROWS ( Claims ), Claims[Readmit Flag] = "Y" ),
              COUNTROWS ( Claims )
            )
          formatString: 0.0%

        measure 'Paid by Paid Date' = CALCULATE ( [Total Paid], USERELATIONSHIP ( Claims[PaidDateKey], 'Date'[DateKey] ) )

        measure 'Paid LY' = CALCULATE ( [Total Paid], SAMEPERIODLASTYEAR ( 'Date'[Date] ) )

        measure 'Senior Paid' = CALCULATE ( [Total Paid], 'Age Band'[Age Band] IN { "65-74", "75+" } )

        measure 'Spouse Paid' = CALCULATE ( [Total Paid], Members[Relationship] = "Spouse" )

        measure 'Members in Groups' = CALCULATE ( DISTINCTCOUNT ( Members[MemberKey] ), 'Member Group' )

        measure 'High Drug Claims' = CALCULATE ( COUNTROWS ( Claims ), Claims[Cost Band] = "High drug" )

        measure 'Selected Year Paid' =
            VAR y = MAX ( 'Report Years'[Year] )
            RETURN CALCULATE ( [Total Paid], 'Date'[Year] = y )

        measure 'Paid Header' = SELECTEDVALUE ( 'Amount Headers'[Header], "Paid" )

        measure 'Claim Type Count' = COUNTROWS ( 'Claim Types' )

      relationship 10000000-0000-4000-8000-000000000001
        fromColumn: Claims.MemberKey
        toColumn: Members.MemberKey

      relationship 10000000-0000-4000-8000-000000000002
        fromColumn: Claims.ServiceDateKey
        toColumn: Date.DateKey

      relationship 10000000-0000-4000-8000-000000000003
        isActive: false
        fromColumn: Claims.PaidDateKey
        toColumn: Date.DateKey

      relationship 10000000-0000-4000-8000-000000000004
        fromColumn: Members.GenderKey
        toColumn: Gender.GenderKey

      relationship 10000000-0000-4000-8000-000000000005
        fromColumn: Members.AgeBandID
        toColumn: 'Age Band'.AgeBandID

      relationship 10000000-0000-4000-8000-000000000006
        crossFilteringBehavior: bothDirections
        fromColumn: 'Member Group'.MemberKey
        toColumn: Members.MemberKey

      relationship 10000000-0000-4000-8000-000000000007
        fromColumn: 'Member Group'.GroupKey
        toColumn: Groups.GroupKey
"""


def main():
    out = []
    for ln in SRC.strip("\n").splitlines():
        lead = len(ln) - len(ln.lstrip(" "))
        out.append("\t" * (lead // 2) + ln.lstrip(" ") if ln.strip() else "")
    pathlib.Path(__file__).with_name("model.tmdl").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
